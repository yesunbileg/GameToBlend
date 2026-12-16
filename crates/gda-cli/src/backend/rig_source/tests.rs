use super::binary::{controller, shapes, Reader};
use super::clip::{read_stream, Dense};
use super::*;

#[test]
fn preserves_controller_positions_and_rejects_damaged_tail() {
    let mut b = vec![0u8; 8 + 4 * 10];
    // Aligned empty name, controller size, two empty arrays, ValueArrayConstant,
    // six empty default value arrays, empty TOS. Clip occurrences do not dedup.
    b.extend(2u32.to_le_bytes());
    for _ in 0..2 {
        b.extend(1i32.to_le_bytes());
        b.extend((-92i64).to_le_bytes());
    }
    b.extend([0u8; 16]);
    assert_eq!(controller(&b).unwrap(), [(1, -92), (1, -92)]);
    for n in 0..b.len() {
        assert!(controller(&b[..n]).is_err());
    }
    b.push(0);
    assert!(controller(&b).is_err());
}

#[test]
fn shape_ranges_reject_overlap_bad_indices_and_non_finite_values() {
    let mut b = vec![0u8; 8];
    b.extend(1u32.to_le_bytes());
    b.extend(0.25f32.to_le_bytes());
    b.extend([0u8; 32]);
    b.extend(3u32.to_le_bytes());
    for n in [1u32, 0, 1, 0, 1, 1, 65, 9, 0, 1, 1, 100f32.to_bits()] {
        b.extend(n.to_le_bytes());
    }
    let value = shapes(&b, 4).unwrap();
    assert_eq!(value["channels"][0]["name"], "A");
    assert_eq!(value["deltas"][0][0], 3);
    assert!(shapes(&b, 3).is_err());
    let mut empty = b.clone();
    empty[60..64].fill(0);
    assert!(shapes(&empty, 4).is_err());
    b[12..16].copy_from_slice(&f32::NAN.to_le_bytes());
    assert!(shapes(&b, 4).is_err());
}

#[test]
fn permits_only_verified_single_frame_non_neutral_default() {
    let shape = json!({
        "channels":[{"name":"Eye_Closed", "frame":0}],
        "frames":[{"weight":100.0}]
    });
    let check =
        |key: &str, weights: &[Value]| binary::static_shape_defaults(key, &shape, weights, false);
    assert!(check(AUTHORED_MORPH_RENDERER, &[json!(45.79999923706055)]).is_ok());
    assert!(check("unreviewed", &[json!(0.)]).is_ok());
    assert!(check("unreviewed", &[json!(45.79999923706055)]).is_err());
    for bad in [json!(-1.), json!(101.), json!(null), json!(true)] {
        assert!(check(AUTHORED_MORPH_RENDERER, &[bad]).is_err());
    }
    assert!(check(AUTHORED_MORPH_RENDERER, &[]).is_ok());
    assert!(check(AUTHORED_MORPH_RENDERER, &[json!(0.), json!(0.)]).is_err());
}

fn frame(v: &mut Vec<u8>, t: f32, x: f32) {
    v.extend(t.to_le_bytes());
    v.extend(1u32.to_le_bytes());
    v.extend(0u32.to_le_bytes());
    for a in [1., 0., 0., x] {
        v.extend(a.to_le_bytes());
    }
}

#[test]
fn streamed_is_cubic_at_half_time_and_terminal_is_held() {
    let mut b = vec![];
    frame(&mut b, f32::MIN, 5.);
    frame(&mut b, 0., 4.);
    frame(&mut b, 1., 5.);
    b.extend(f32::INFINITY.to_le_bytes());
    b.extend(0u32.to_le_bytes());
    let s = read_stream(&b, 1).unwrap();
    assert_eq!(s[0].value(0.5), 4.125);
    assert_eq!(s[0].value(1.1), 5.);
    assert!(read_stream(&b[..b.len() - 8], 1).is_err());
    assert!(read_stream(&b, 2).is_err());
    b[36..40].copy_from_slice(&1u32.to_le_bytes());
    assert!(read_stream(&b, 1).is_err());
}

#[test]
fn dense_is_interleaved_with_its_own_clock_and_count() {
    let mut bytes = vec![];
    for n in [
        2u32,
        2,
        4f32.to_bits(),
        1f32.to_bits(),
        4,
        0,
        5f32.to_bits(),
        2f32.to_bits(),
        6f32.to_bits(),
    ] {
        bytes.extend(n.to_le_bytes());
    }
    let d = Dense::read(&mut Reader::new(&bytes)).unwrap();
    assert_eq!(d.values(1.125), vec![1., 5.5]);
    assert_eq!(d.values(1.25), vec![2., 6.]);
    bytes[16] = 3;
    assert!(Dense::read(&mut Reader::new(&bytes)).is_err());
}

#[test]
fn no_substitution_for_wrong_bones_missing_parents_or_ambiguous_paths() {
    assert_eq!(crc32("Root/Leg"), 0xb0a24c8b);
    assert!(validate_joints(&[(0, 1), (0, 1)], &[(0, 1), (0, 2)], 2).is_err());
    assert!(validate_joints(&[(0, 1), (0, 3)], &[(0, 1), (0, 2)], 2).is_err());
    assert!(validate_joints(&[(0, 1)], &[(0, 1), (0, 2)], 2).is_err());
    let paths = vec![(1u32, "a".into()), (1, "b".into())];
    assert!(unique_target(&paths, 1).is_err());
    assert!(unique_target(&paths, 2).is_err());
}

#[test]
fn a_terminator_without_an_initializer_requires_zero_stream_curves() {
    let mut bytes = f32::INFINITY.to_le_bytes().to_vec();
    bytes.extend(0u32.to_le_bytes());
    assert!(read_stream(&bytes, 0).unwrap().is_empty());
    assert!(read_stream(&bytes, 1).is_err());
    bytes.push(0);
    assert!(read_stream(&bytes, 0).is_err());
}
