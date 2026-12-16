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
