import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'training'))
from landmarks import features, WIDTH, save, validate
from record_clinical import folder, SIGNS, PHRASES
from include_data import manifests, unpack, safe_path
from extract_keypoints import extract
from recognizer.server import decode, PACKET


def sample():
    pts=[SimpleNamespace(x=i/500,y=i/600,z=-i/900) for i in range(478)]
    return features(SimpleNamespace(left_hand_landmarks=pts[:21],right_hand_landmarks=[],
                                    pose_landmarks=pts[:33],face_landmarks=pts))


class TestCapture(unittest.TestCase):
    def test_layout_and_packet(self):
        row=sample()
        self.assertEqual(WIDTH,253)
        self.assertEqual(row[:4].tolist(),[1,0,1,1])
        self.assertTrue(np.all(row[67:130]==0))
        self.assertAlmostEqual(row[130+3*3],11/500)
        self.assertAlmostEqual(row[163],70/500)
        packet=PACKET.pack(1,534.5,16/9,*row)
        self.assertEqual(len(packet),1024)
        stamp,received=decode(packet)
        self.assertEqual(stamp,534.5)
        np.testing.assert_array_equal(row,received)
        for bad in [packet[:-1],b'',PACKET.pack(1,2,1,*([float('nan')]*253))]:
            with self.assertRaises(ValueError):
                decode(bad)

    def test_labels_and_signer_rules(self):
        self.assertEqual(len(set(SIGNS)),45)
        self.assertEqual(len(PHRASES),15)
        for label,prompt in PHRASES.items():
            self.assertLessEqual(set(prompt['glosses']),set(SIGNS))
            self.assertTrue(3<=len(prompt['glosses'])<=5)
            self.assertIn('phrases',folder('S05',label).parts)
            with self.assertRaises(ValueError):
                folder('S01',label)
        with self.assertRaises(ValueError):
            folder('../S05','HEAD')

    def test_review_and_save(self):
        with tempfile.TemporaryDirectory() as d:
            target = folder('S01','HEAD',Path(d))/'001.npy'
            save(target,[sample()]*10)
            self.assertEqual(np.load(target,allow_pickle=False).shape,(10,253))
            with self.assertRaises(FileExistsError):
                save(target,[sample()]*9)
        for bad in [[],[sample()]*2,np.zeros((12,WIDTH)),np.ones((15,45))]:
            with self.assertRaises(ValueError):
                validate(bad)

    def test_archive_and_splits(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            (base/'splits').mkdir()
            for key in ('train','test','val'):
                (base/'splits'/f'include50_{key}.txt').write_text(f'Jobs/84. Teacher/{key}.MOV')
            entries=manifests('include50',base=base)
            with zipfile.ZipFile(base/'part.zip','w') as z:
                for p in entries:
                    z.writestr('INCLUDE/'+str(p),b'fixture')
                z.writestr('../unlisted.mp4',b'fixture')
            needed=set(entries)
            unpack(base/'part.zip',needed,base/'raw')
            self.assertFalse(needed)
            self.assertEqual(len(list((base/'raw').rglob('*.MOV'))),3)
            (base/'splits/include50_test.txt').write_text('Jobs/84. Teacher/train.MOV')
            with self.assertRaises(ValueError):
                manifests('include50',base=base)
            with self.assertRaises(ValueError):
                safe_path('../files/secret.mov')

    def test_video_decode_and_extraction(self):
        class Fake:
            def __call__(self,frame,ms):
                self.last=ms
                return sample()
            def close(self):
                pass
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d)/'clip.avi'
            dest=Path(d)/'rows.npy'
            out=cv2.VideoWriter(str(clip),cv2.VideoWriter_fourcc(*'MJPG'),15,(64,48))
            self.assertTrue(out.isOpened())
            for i in range(12):
                out.write(np.full((48,64,3),10*i,dtype=np.uint8))
            out.release()
            self.assertEqual(extract(clip,dest,Fake),'saved')
            self.assertEqual(np.load(dest).shape,(12,WIDTH))
            self.assertEqual(extract(clip,dest,Fake),'existing')
