"""Unit tests of bounded, read-only source shape metadata handling."""
import struct
import unittest

from character_source import raw_shape_prefix

def packed_shape(index=1, bad_flag=0, length=36):
    # Exact named Unity Mesh prefix with 1 submesh and one morph frame.
    return (struct.pack("<I4sI",4,b"Mesh",1) + bytes(48)
        + struct.pack("<I9fI",1, .25,.5,.75, 1.,2.,3., 4.,5.,6.,index)
        + struct.pack("<III2B2x",1,0,1,1,bad_flag)
        + struct.pack("<II4sIii",1,4,b"face",123,0,1)
        + struct.pack("<If",1,100.)
        + struct.pack("<I16f",1,*([1.0,0,0,0]*4)))[:length or None]

class MorphPrefix(unittest.TestCase):
    def test_preserves_native_delta_channels_and_flags(self):
        a,b=raw_shape_prefix(packed_shape(length=0),2)
        self.assertEqual(a[0],{"name":"face","hash":123,"frames":[
            {"weight":100.,"normal":True,"tangent":False,"deltas":[
                [1,[.25,.5,.75],[1.,2.,3.],[4.,5.,6.]]]}]})
        self.assertEqual(len(b),1)

    def test_rejects_truncation_bad_vertex_and_nonbool(self):
        for data in (packed_shape(),packed_shape(index=2,length=0),packed_shape(bad_flag=2,length=0)):
            with self.assertRaises(ValueError): raw_shape_prefix(data,2)

    def test_no_silent_nonidentity_native_matrix_layout(self):
        _,b=raw_shape_prefix(packed_shape(length=0),2)
        self.assertEqual(b[0][0],[1.0,0.,0.,0.])
        self.assertEqual(b[0][3],[1.0,0.,0.,0.])

    def test_similarity_proof_distinguishes_uniform_affine_and_anisotropy(self):
        from character_source import bind_similarity
        def diag(a,b,c):
            return [[a,0.,0.,.25],[0.,b,0.,1.],[0.,0.,c,-.5],[0.,0.,0.,1.]]
        self.assertEqual(bind_similarity(diag(100,100,100)), (100.,0.))
        for bad in (diag(100,100,99),diag(-100,100,100),diag(0,1,1)):
            with self.assertRaises(ValueError): bind_similarity(bad)
