"""The cache may be malformed or truncated. Never trust it, mutate it or delete the raw worker file."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import auto_export
from game_direct_api import static_archive as arc, library_gate as gate


class StaticArchive(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.store=self.root/'static-archive'
        self.rows=[]
        for i in range(5):
            vid=str(i)*64
            raw=self.root/'batch'/'PREVIEW'/vid/'asset.blend'
            raw.parent.mkdir(parents=True)
            raw.write_bytes(b'BLENDER' + b'0123456789'*1000 + bytes([i]))
            q=dict(variant_id=vid,status='PREVIEW',sha256=gate.file_hash(raw),
                   asset_path=f'batch/PREVIEW/{vid}/asset.blend',texture_id='a'*64)
            if i>0:
                q['emission_texture_id']='e'*64
            if i>1:
                q.update(typed_slots=True,ao_texture_id='c'*64)
            if i>3:
                q['ao_texture_id']='d'*64
            self.rows.append(q)
        (self.root/'records.jsonl').write_bytes(b''.join(map(gate.encode,self.rows)))

    def raw(self,row):
        return self.root/row['asset_path']

    def materialize(self,q):
        with arc.materialized(self.root/'batch',q['variant_id'],q['sha256'],case=q) as file:
            self.assertEqual(gate.file_hash(file),q['sha256'])
            return file

    def test_raw_unchanged_primary_dual_dictionary_is_detached_and_every_file_reconstructs(self):
        records=[]
        for row in self.rows:
            self.assertEqual(self.materialize(row),self.raw(row))
            proof=arc.archive(batch=self.root,row=row)
            self.assertEqual(proof['sha256'],row['sha256'])
            self.assertEqual(proof['variant_id'],row['variant_id'])
            self.assertEqual(proof,arc.archive(batch=self.root,row=row))
            encoded=self.store/(row['variant_id']+'.zst')
            self.assertEqual(proof['encoded_bytes'],encoded.stat().st_size)
            self.assertEqual(proof['encoded_sha256'],gate.file_hash(encoded))
            records.append(proof['dictionary_sha256'])
            self.assertEqual(gate.file_hash(self.raw(row)),row['sha256'])
            self.raw(row).unlink()
            self.assertFalse(self.materialize(row).exists())
        self.assertEqual(records,[self.rows[i]['sha256'] for i in (1,1,2,2,4)])
        self.assertTrue(all(p.stat().st_nlink==1 for p in self.store.iterdir()))

    def test_corrupted_encoded_bytes_metadata_or_dictionary_never_reused(self):
        q=self.rows[0]
        arc.archive(batch=self.root,row=q)
        self.raw(q).unlink()
        for file in list(self.store.iterdir()):
            original=file.read_bytes()
            file.chmod(0o600)
            file.write_bytes(original[:-1])
            with self.assertRaises(ValueError):
                self.materialize(q)
            file.write_bytes(original)
            self.materialize(q)
        with self.assertRaises(ValueError):
            self.materialize(dict(q,sha256='f'*64))
        with self.assertRaises(ValueError):
            self.materialize(dict(q,typed_slots=True,emission_texture_id='e'*64))

    def test_codec_failure_keeps_raw_and_unpublished(self):
        q=self.rows[0]
        with patch.object(arc,'_codec',side_effect=subprocess.CalledProcessError(1,['zstd'])):
            with self.assertRaises((ValueError,subprocess.SubprocessError)):
                arc.archive(batch=self.root,row=q)
        self.assertFalse((self.store/(q['variant_id']+'.json')).exists())
        self.assertEqual(gate.file_hash(self.raw(q)),q['sha256'])
        arc.archive(batch=self.root,row=q)

    def test_compacted_prefix_verified_and_copied_to_new_private_run(self):
        import qa_auto_ledger as qa
        from resume import Resume, cache_key
        from test_dots_batch import DualProof, key
        fixture=DualProof()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root=fixture.root
        worker=root/'batch'
        worker.mkdir()
        row=fixture.row()
        recipe=dict(build=fixture.base['build'])
        row['cache_key']=cache_key(fixture.case,key(90),recipe)
        (root/'PREVIEW').rename(worker/'PREVIEW')
        (worker/'outcome.jsonl').write_bytes(gate.encode(row)+b'{"partial":')
        public=dict(row,asset_path='batch/'+row['asset_path'],sha256=row['artifact_sha256'])
        (root/'records.jsonl').write_bytes(gate.encode(public))
        arc.archive(batch=root,row=public)
        (root/public['asset_path']).unlink()
        self.assertEqual(qa.preview(worker,row,fixture.base,False),(row['bytes'],1))
        cache=Resume(worker,recipe)
        preview=qa.preview
        with patch.object(qa,'preview',lambda p,q,b,scan: preview(p,q,b,False)):
            self.assertEqual(cache.restore(fixture.case,key(90),root/'new'),'hit')
            self.assertEqual(gate.file_hash(root/'new'),row['artifact_sha256'])
            self.assertFalse((root/public['asset_path']).exists())
            (root/'static-archive'/('dictionary.bin')).unlink()
            self.assertEqual(cache.restore(fixture.case,key(90),root/'next'),'invalid')
            self.assertFalse((root/'next').exists())

    def test_no_symlink_or_foreign_filename(self):
        q=self.rows[0]
        for altered in (dict(q,asset_path='../elsewhere'),dict(q,variant_id='..'),dict(q,sha256='b'*64)):
            with self.assertRaises(ValueError):
                arc.archive(batch=self.root,row=altered)
        self.store.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            arc.archive(batch=self.root,row=q)
        self.store.unlink()
        arc.archive(batch=self.root,row=q)
        self.raw(q).unlink()
        self.raw(q).symlink_to(self.root/'missing')
        with self.assertRaises(ValueError):
            self.materialize(q)
        self.raw(q).unlink()
        encoded=self.store/(q['variant_id']+'.zst')
        backup=self.root/'outside'
        encoded.rename(backup)
        encoded.symlink_to(backup)
        with self.assertRaises(ValueError):
            self.materialize(q)

    def test_rolling_worker_archive_before_records_and_canonical_staging(self):
        q=self.rows[1]
        (self.root/"records.jsonl").unlink()
        raw=self.raw(q)
        proof=arc.compact_worker(batch=self.root,row=q)
        self.assertFalse(raw.exists())
        self.assertFalse((self.root/"records.jsonl").exists())
        (self.root/"records.jsonl").write_bytes(gate.encode(q))
        with arc.present(batch=self.root,row=q) as current:
            self.assertEqual(current,raw)
            self.assertEqual(gate.file_hash(current),q["sha256"])
            self.assertEqual(arc.archive(batch=self.root,row=q),proof)
        self.assertFalse(raw.exists())
        with arc.present(batch=self.root,row=q) as again:
            self.assertEqual(gate.file_hash(again),q["sha256"])
            again.unlink()  # already retired by the library owner
        self.assertFalse(raw.exists())
        with self.assertRaises(RuntimeError):
            with arc.present(batch=self.root,row=q):
                raise RuntimeError("abort marking")
        self.assertFalse(raw.exists())
        self.materialize(q)

    def test_present_never_removes_an_existing_raw_or_edited_copy(self):
        q=self.rows[0]
        raw=self.raw(q)
        with arc.present(batch=self.root,row=q) as found:
            self.assertEqual(found,raw)
        self.assertTrue(raw.exists())
        arc.archive(batch=self.root,row=q)
        raw.unlink()
        with self.assertRaises(ValueError):
            with arc.present(batch=self.root,row=q) as edited:
                edited.chmod(0o600)
                edited.write_bytes(b'edited')
        self.assertEqual(raw.read_bytes(),b'edited')

    def test_archive_partial_publication_recovered_without_losing_raw(self):
        q=self.rows[0]
        raw=self.raw(q)
        (self.root/"records.jsonl").unlink()
        publish=arc._publish
        def fail_proof(src,dest):
            if dest.suffix=='.json': raise OSError(28,"disk full")
            return publish(src,dest)
        with patch.object(arc,"_publish",side_effect=fail_proof),self.assertRaises(OSError):
            arc.compact_worker(batch=self.root,row=q)
        self.assertEqual(gate.file_hash(raw),q["sha256"])
        self.assertEqual(self.materialize(q),raw)
        proof=arc.compact_worker(batch=self.root,row=q)
        self.assertEqual(proof["sha256"],q["sha256"])
        self.assertFalse(raw.exists())
        self.materialize(q)

    def test_disk_expansion_budget_and_previous_publication_fence(self):
        from types import SimpleNamespace
        q=self.rows[1]
        raw=self.raw(q)
        arc.archive(batch=self.root,row=q)
        raw.unlink()
        with patch("shutil.disk_usage",return_value=SimpleNamespace(free=575<<20)):
            with self.assertRaises(OSError):
                with arc.present(batch=self.root,row=q): self.fail("insufficient disk")
            with self.assertRaises(OSError): self.materialize(q)
        self.assertFalse(raw.exists())
        nested=self.root/"prior"
        nested.mkdir()
        for n in ("batch","records.jsonl","static-archive"):
            (self.root/n).rename(nested/n)
        (self.root/"sealed.sha256").write_bytes(b"sealed")
        with self.assertRaises(ValueError):
            with arc.present(batch=nested,row=q): self.fail("previous publication")
        with arc.materialized(nested/"batch",q["variant_id"],q["sha256"],case=q) as check:
            self.assertEqual(gate.file_hash(check),q["sha256"])
        self.assertFalse((nested/q["asset_path"]).exists())


class RollingCoordinator(unittest.TestCase):
    """Exercise the real coordinator/journal, not the quality of a synthetic asset."""

    def run_coordinator(self, folder, *, interrupt=False):
        from types import SimpleNamespace
        import time
        import parallel_limits as limits
        from test_pool_export import PoolFixture
        from resume import Resume
        f=PoolFixture(folder,1)
        f.output=f.root/"batch"
        f.output.mkdir(mode=0o700)
        packets=f.output/"packets"
        packets.mkdir(mode=0o700)
        # No child process, server, or Unity asset is needed to test write order.
        with patch.object(limits,"_kib",return_value=8192*1024):
            bounds=limits.allocation(1)
        data=b"synthetic-complete-raw"
        witness=b"synthetic-proof"
        def fake_build(blender,case,reply,packet,temp,*args,**kwargs):
            d=temp/"result"
            d.mkdir()
            (d/"asset.blend").write_bytes(data)
            (d/"receipt.json").write_bytes(witness)
            (d/"rgb.json").write_bytes(witness)
            return dict(artifact_sha256=gate.digest(data),receipt_sha256=gate.digest(witness),
                        rgb_sha256=gate.digest(witness),bytes=len(data)+2*len(witness),
                        ready=False,runtime_verified=False)
        calls=[]
        archive=arc.compact_worker
        def inspect(**kw):
            q,=gate.records(f.output,"outcome.jsonl")
            self.assertEqual(q["artifact_sha256"],kw["row"]["sha256"])
            self.assertEqual(gate.file_hash(f.output/q["asset_path"]),q["artifact_sha256"])
            calls.append(q["variant_id"])
            if interrupt: raise OSError(28,"disk full")
            return archive(**kw)
        with (f.output/"concurrency.jsonl").open("xb") as log,limits.Audit(log,bounds) as audit, \
             f.fake_native(f.engine,f.source,packets,log) as worker, \
             patch.object(auto_export,"isolated_build",side_effect=fake_build), \
             patch.object(arc,"compact_worker",side_effect=inspect):
            worker.close=lambda:None
            audit.native_start(worker)
            session=SimpleNamespace(output=f.output,started=time.monotonic(),worker=worker,audit=audit,
                        limits=bounds,progress=SimpleNamespace(record=lambda *a,**kw:None),
                        compact_workers=True,cache=Resume(None,{}))
            def run():
                return auto_export.export_all(f.engine,f.engine,f.source,f.census,f.output,8,1,20,1,session=session)
            if interrupt:
                with self.assertRaisesRegex(auto_export.LedgerWriteError,"journal preserved"): run()
                self.assertFalse((f.output/"summary.json").exists())
            else:
                summary=run()
                self.assertEqual(summary["retained_bytes"],len(data)+2*len(witness))
        self.assertEqual(calls,f.ids)
        row,=gate.records(f.output,"outcome.jsonl")
        raw=f.output/row["asset_path"]
        self.assertEqual(raw.exists(),interrupt)
        with arc.materialized(f.output,row["variant_id"],row["artifact_sha256"],case=row) as file:
            self.assertEqual(file.read_bytes(),data)

    def test_verified_prefix_retained_when_publication_archival_stops(self):
        for interrupted in (False,True):
            with self.subTest(interrupt=interrupted),TemporaryDirectory() as tmp:
                self.run_coordinator(tmp,interrupt=interrupted)

    def test_only_explicit_retained_batches_enable_rolling_archival(self):
        from export_batch import options,parser
        args=parser().parse_args(["--compact-workers"])
        with self.assertRaises(ValueError):
            options(args)
        args.retain_packets=True
        identity=options(args)
        args.compact_workers=False
        self.assertEqual(options(args),identity)
