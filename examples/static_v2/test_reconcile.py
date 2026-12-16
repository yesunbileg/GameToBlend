from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reconcile import _same,reference,PLACEMENT,VISUAL


class Identity(unittest.TestCase):
    def test_same_owner_never_hides_changed_slot_source_or_transform(self):
        original={k:"a"*64 for k in (*VISUAL,*PLACEMENT)}
        original.update(offset=2,slot=0,scene="fixture",transform=dict(position=[1,2,3],parents=[]))
        for k,v in (("renderer_id","a"*63+"b"),("slot",False),("offset",2.0),("scene","other"),
                    ("transform",dict(position=[1,3,2],parents=[])),("variant_id",None)):
            self.assertFalse(_same(original,dict(original,**{k:v}),PLACEMENT))
        changed=deepcopy(original)
        changed.pop("emission_texture_id")
        self.assertTrue(_same(original,changed,PLACEMENT))
        self.assertFalse(_same(original,changed,VISUAL))

    def test_naked_counters_are_not_a_baseline(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"summary.json").write_text('{"schema":"gdatb.batch.v1","unique_variants":179,"build_id":"wrong"}')
            with self.assertRaises(ValueError): reference(root)
