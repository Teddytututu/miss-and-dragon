"""Private avatar caching through the HTTP entry point."""
from pathlib import Path
import http.client
import os
import re
import tempfile
import threading
import unittest
from board.project import initialize
from board.app import ASSETS,create_server
from board.file_cache import Addresses,FileCache

class MediaCache(unittest.TestCase):
    def test_private_cache_revalidation_and_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            initialize(root,'Media example')
            path=root/'attachments/generated/Claude/avatar.svg'
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
            server=create_server(root,port=0)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            def request(url,headers=None):
                connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                connection.request('GET',url,headers=headers or {})
                response=connection.getresponse()
                result=response.status,response.read(),dict(response.getheaders())
                connection.close()
                return result
            try:
                status,body,headers=request('/generated/Claude/avatar.svg')
                self.assertEqual(status,200)
                self.assertEqual(headers['Cache-Control'],'private, max-age=60')
                self.assertIn('sandbox',headers['Content-Security-Policy'])
                etag=headers['ETag']
                status,body,headers=request('/generated/Claude/avatar.svg',{'If-None-Match':etag})
                self.assertEqual((status,body),(304,b''))
                dated={'If-Modified-Since':headers['Last-Modified']}
                self.assertEqual(request('/generated/Claude/avatar.svg',dated)[:2],(304,b''))
                path.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"><title>Updated</title></svg>')
                status,body,headers=request('/generated/Claude/avatar.svg',{'If-None-Match':etag})
                self.assertEqual(status,200)
                self.assertNotEqual(headers['ETag'],etag)
                self.assertIn(b'Updated',body)
                os.utime(path,(path.stat().st_atime,path.stat().st_mtime+2))
                status,body,headers=request('/generated/Claude/avatar.svg',dated)
                self.assertEqual(status,200)
                self.assertIn(b'Updated',body)
                for url in ['/api/board','/api/discussion']:
                    self.assertEqual(request(url)[2]['Cache-Control'],'no-store, private')
                self.assertEqual(request('/sticker/owner-calm.webp')[2]['Cache-Control'],'private, max-age=60')
            finally:
                server.shutdown();server.server_close();thread.join()

    def test_page_files_are_kept_for_a_year_under_an_address_that_follows_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            initialize(root,'Address example')
            server=create_server(root,port=0)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            def request(url):
                connection=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                connection.request('GET',url)
                response=connection.getresponse()
                result=response.status,response.read(),response.getheader('Cache-Control')
                connection.close()
                return result
            year='private, max-age=31536000, immutable'
            try:
                page=request('/')[1].decode()
                files=re.findall(r'(?:src|href)="(/[a-z0-9-]+\.(?:js|css))([^"]*)"',page)
                self.assertGreater(len(files),40)
                for name,version in files:
                    self.assertRegex(version,r'^\?v=[0-9a-f]{12}$',name)
                    status,body,kept=request(name+version)
                    self.assertEqual((status,kept),(200,year),name)
                    self.assertEqual(body,request(name)[1],name)
                for sheet in ('/room-paper.css','/xiaolai.css'):
                    links=re.findall(r'url\((/[^)]+)\)',request(sheet)[1].decode())
                    self.assertTrue(links,sheet)
                    for link in set(links):self.assertEqual(request(link)[::2],(200,year),link)
                # An address from before an update must not pin the new file, nor the other way round.
                self.assertEqual(request('/motion.js?v=000000000000')[2],'private, max-age=60')
                self.assertRegex(request('/help')[1].decode(),r'href="/xiaolai\.css\?v=[0-9a-f]{12}"')
            finally:
                server.shutdown();server.server_close();thread.join()

    def test_new_picture_renews_the_style_sheet_that_shows_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'a.css').write_text('p{background:url(/b.webp)}',encoding='utf-8');(root/'b.webp').write_bytes(b'one')
            addresses=Addresses(FileCache(),lambda route:root/route[1:])
            link='<link href="/a.css"><script src="/gone.js"></script>'
            before=addresses.name(link)
            self.assertRegex(before,r'^<link href="/a\.css\?v=[0-9a-f]{12}"><script src="/gone\.js"></script>$')
            self.assertEqual(addresses.name(link),before)
            (root/'b.webp').write_bytes(b'another picture')
            after=addresses.name(link)
            self.assertNotEqual(after,before)
            (root/'b.webp').unlink()
            self.assertEqual(addresses.read(root/'a.css')[0],b'p{background:url(/b.webp)}')
            self.assertNotEqual(addresses.name(link),after)

    def test_handwriting_comes_in_pieces_with_everyday_characters_last(self):
        sheet=(ASSETS/'xiaolai.css').read_text(encoding='utf-8')
        pieces=re.findall(r'url\(/(xiaolai-\d\.woff2)\)[^}]*unicode-range:([^}]+)}',sheet)
        self.assertEqual([name for name,_ in pieces],[f'xiaolai-{n}.woff2' for n in reversed(range(7))])
        self.assertTrue(all((ASSETS/name).is_file() for name,_ in pieces))
        # Where ranges overlap a browser takes the later rule, so the first piece has to be written last.
        def holds(spans,letter):
            ends=[span.strip()[2:].split('-') for span in spans.split(',')]
            return any(int(span[0],16)<=ord(letter)<=int(span[-1],16) for span in ends)
        for letter in '研究看板讨论室安排结果，。Aa1':self.assertTrue(holds(pieces[-1][1],letter),letter)

if __name__=='__main__':unittest.main()
