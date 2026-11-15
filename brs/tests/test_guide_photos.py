"""Protect reference photo attribution and prevent stale identity/photo pairings."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlparse
from PIL import Image

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
from app import create_app
from storage import update_record

class GuidePhotoTests(unittest.TestCase):
    def test_attributed_assets_and_identity_change(self):
        manifest=json.loads((HERE/'guide_photos.json').read_text(encoding='utf-8'))
        self.assertTrue(manifest)
        for photo in manifest.values():
            self.assertTrue(photo['url'].startswith('/static/guide-photos/'))
            self.assertTrue((HERE/photo['url'].lstrip('/')).is_file())
            self.assertTrue(photo['credit'])
            self.assertTrue(photo['source_url'].startswith('https://'))
            self.assertTrue(photo['license_url'].startswith('https://'))
            self.assertTrue(photo['rights_status'])
            self.assertGreater(photo['width'],0)
            if photo.get('thumb_url'):
                self.assertTrue(photo['thumb_url'].startswith('/static/guide-photos/hd/thumbs/'))
                with Image.open(HERE/photo['thumb_url'].lstrip('/')) as thumb:
                    self.assertLessEqual(thumb.width,480)
                    self.assertLessEqual(thumb.height,360)
                with Image.open(HERE/photo['url'].lstrip('/')) as full:
                    self.assertEqual(full.size,(photo['width'],photo['height']))
                self.assertEqual(urlparse(photo['license_url']).hostname,'creativecommons.org')
                self.assertTrue(photo.get('identity_evidence'))
                self.assertTrue(photo.get('source_sha256'))
        engine=type('MetadataOnlyRecognizer',(),{'catalogue_profile':'combined634'})()
        with tempfile.TemporaryDirectory(prefix='guide_check_',dir=HERE) as temporary:
            app=create_app(temporary,engine,testing=True)
            client=app.test_client()
            rows=client.get('/api/species').get_json()['records']
            illustrated=next(r for r in rows if 'photo' in r)
            self.assertEqual(illustrated['photo']['scientific_name'],illustrated['scientific_name'])
            index=illustrated['id']
            self.assertIn('photo',client.get(f'/api/species/{index}').get_json())
            update_record(app.extensions['bird_database'],index,{'scientific_name':'Creator corrected identity'})
            self.assertNotIn('photo',client.get(f'/api/species/{index}').get_json())

if __name__=='__main__':unittest.main()
