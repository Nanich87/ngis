"""Tests for WMS / WFS services (server/ows.py and the /services API).

    python3 -m unittest discover -s tests -v

A small fake OGC server runs in the test process. The API tests start the nGIS server with
NGIS_OWS_ALLOW_PRIVATE=1 so it may connect to it on 127.0.0.1; the default (public https only)
is tested separately.
"""
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

from support import ServerTestCase

import ows  # server/ows.py

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32

WMS_130 = b'''<?xml version="1.0" encoding="UTF-8"?>
<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms">
  <Service><Name>WMS</Name><Title>Test WMS</Title></Service>
  <Capability>
    <Request><GetMap><Format>image/jpeg</Format><Format>image/png</Format></GetMap></Request>
    <Layer>
      <Title>Root</Title>
      <CRS>EPSG:4326</CRS><CRS>CRS:84</CRS>
      <Layer queryable="1"><Name>parcels</Name><Title>Parcels</Title><CRS>EPSG:7801</CRS></Layer>
      <Layer><Name>roads</Name><Title>Roads</Title><CRS>EPSG:3857</CRS></Layer>
    </Layer>
  </Capability>
</WMS_Capabilities>'''

WMS_111 = b'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE WMT_MS_Capabilities SYSTEM "http://schemas.opengis.net/wms/1.1.1/WMS_MS_Capabilities.dtd">
<WMT_MS_Capabilities version="1.1.1">
  <Service><Name>OGC:WMS</Name><Title>Old WMS</Title></Service>
  <Capability>
    <Request><GetMap><Format>image/gif</Format></GetMap></Request>
    <Layer><Title>Root</Title><SRS>EPSG:4326 EPSG:900913</SRS>
      <Layer><Name>a</Name><Title>A</Title></Layer>
    </Layer>
  </Capability>
</WMT_MS_Capabilities>'''

WFS_200 = b'''<?xml version="1.0" encoding="UTF-8"?>
<wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ows="http://www.opengis.net/ows/1.1">
  <ows:ServiceIdentification><ows:Title>Test WFS</ows:Title></ows:ServiceIdentification>
  <ows:OperationsMetadata>
    <ows:Operation name="GetFeature">
      <ows:Parameter name="outputFormat"><ows:AllowedValues>
        <ows:Value>application/gml+xml; version=3.2</ows:Value><ows:Value>application/json</ows:Value>
      </ows:AllowedValues></ows:Parameter>
    </ows:Operation>
  </ows:OperationsMetadata>
  <wfs:FeatureTypeList>
    <wfs:FeatureType><wfs:Name>ns:parcels</wfs:Name><wfs:Title>Parcels</wfs:Title>
      <wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4258</wfs:DefaultCRS><wfs:OtherCRS>urn:ogc:def:crs:EPSG::3857</wfs:OtherCRS>
    </wfs:FeatureType>
    <wfs:FeatureType><wfs:Name>ns:nocrs</wfs:Name><wfs:Title>No CRS</wfs:Title></wfs:FeatureType>
  </wfs:FeatureTypeList>
</wfs:WFS_Capabilities>'''

WFS_100 = b'''<?xml version="1.0"?>
<WFS_Capabilities version="1.0.0" xmlns="http://www.opengis.net/wfs">
  <Service><Name>WFS</Name><Title>Old WFS</Title></Service>
  <Capability><Request><GetFeature><ResultFormat><GML2/><GeoJSON/></ResultFormat></GetFeature></Request></Capability>
  <FeatureTypeList><FeatureType><Name>roads</Name><SRS>EPSG:4326</SRS></FeatureType></FeatureTypeList>
</WFS_Capabilities>'''

EXCEPTION = b'''<?xml version="1.0"?>
<ServiceExceptionReport version="1.3.0" xmlns="http://www.opengis.net/ogc">
  <ServiceException code="LayerNotDefined">Layer   not defined</ServiceException>
</ServiceExceptionReport>'''

GEOJSON = b'{"type":"FeatureCollection","features":[]}'

DESCRIBE = b'''<?xml version="1.0" encoding="UTF-8"?>
<schema xmlns="http://www.w3.org/2001/XMLSchema" xmlns:gml="http://www.opengis.net/gml/3.2">
  <element name="parcels" type="ns:parcelsType" substitutionGroup="gml:AbstractFeature"/>
  <complexType name="parcelsType"><complexContent><extension base="gml:AbstractFeatureType"><sequence>
    <element name="geom" type="gml:MultiSurfacePropertyType"/>
    <element name="number" type="string"/>
    <element name="area" type="double"/>
  </sequence></extension></complexContent></complexType>
</schema>'''


class FakeOws(BaseHTTPRequestHandler):
    """GetCapabilities, GetMap and GetFeature; records every query in `requests`."""
    requests = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        query = {k.upper(): v for k, v in parse_qsl(urlparse(self.path).query, keep_blank_values=True)}
        FakeOws.requests.append(dict(query, PATH=urlparse(self.path).path))
        path = urlparse(self.path).path
        if path == '/redirect':
            return self.reply(302, b'', 'text/plain', Location='/wms?' + urlparse(self.path).query)
        if path == '/error':
            return self.reply(500, b'oops', 'text/plain')
        request = query.get('REQUEST')
        if request == 'GetCapabilities':
            body = WFS_200 if query.get('SERVICE') == 'WFS' else WMS_130
            return self.reply(200, body, 'text/xml')
        if request == 'GetMap':
            if query.get('LAYERS') == 'missing':
                return self.reply(200, EXCEPTION, 'application/vnd.ogc.se_xml')
            if path == '/svg':
                return self.reply(200, b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', 'image/svg+xml')
            return self.reply(200, PNG, 'image/png')
        if request == 'DescribeFeatureType':
            return self.reply(200, DESCRIBE, 'text/xml')
        if request == 'GetFeature':
            return self.reply(200, GEOJSON, 'application/json')
        self.reply(400, b'bad request', 'text/plain')

    def reply(self, status, body, content_type, **headers):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def start_fake():
    server = ThreadingHTTPServer(('127.0.0.1', 0), FakeOws)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# --------------------------------------------------------------------------- module

class AddressTests(unittest.TestCase):
    """Default rules: public https addresses only."""

    def test_valid_address_keeps_its_own_parameters_only(self):
        self.assertEqual(ows.check_url('https://example.com/cgi-bin/wms?map=/x.map&SERVICE=WMS&request=GetMap&Layers=a'),
                         'https://example.com/cgi-bin/wms?map=%2Fx.map')
        self.assertEqual(ows.check_url('  HTTPS://example.com  '), 'https://example.com/')

    def test_invalid_addresses(self):
        for url in ('', 'http://example.com/wms', 'ftp://example.com/', 'javascript:alert(1)', 'https://',
                    'https://user:pass@example.com/', 'https://example.com:0/', 'https://example.com:99999/',
                    'https://exa mple.com/', 'https://example.com/' + 'a' * 3000):
            with self.subTest(url=url):
                with self.assertRaises(ows.OwsError):
                    ows.check_url(url)

    def test_private_addresses_are_refused(self):
        for address in ('127.0.0.1', '10.6.0.12', '192.168.1.1', '172.16.0.1', '169.254.169.254', '100.64.0.1',
                        '0.0.0.0', '::1', 'fe80::1', 'fd00::1', '::ffff:127.0.0.1', '224.0.0.1'):
            with self.subTest(address=address):
                self.assertFalse(ows._allowed_address(address))
        for address in ('217.145.164.218', '8.8.8.8', '2a00:1450:4001:80b::200e'):
            with self.subTest(address=address):
                self.assertTrue(ows._allowed_address(address))

    def test_host_resolving_to_loopback_is_refused(self):
        with self.assertRaises(ows.OwsError) as cm:
            ows.capabilities('wms', 'https://localhost/wms')
        self.assertIn('вътрешна мрежа', cm.exception.args[0])


class CapabilitiesTests(unittest.TestCase):

    def parse(self, kind, body):
        root = ows._parse_xml(body)
        return ows._wms_capabilities(root) if kind == 'wms' else ows._wfs_capabilities(root)

    def test_wms_130_layers_inherit_crs(self):
        result = self.parse('wms', WMS_130)
        self.assertEqual((result['title'], result['version'], result['format']), ('Test WMS', '1.3.0', 'image/png'))
        self.assertEqual(result['layers'], [
            {'name': 'parcels', 'title': 'Parcels', 'crs': ['EPSG:4326', 'CRS:84', 'EPSG:7801']},
            {'name': 'roads', 'title': 'Roads', 'crs': ['EPSG:4326', 'CRS:84', 'EPSG:3857']},
        ])

    def test_wms_111_with_doctype(self):
        result = self.parse('wms', WMS_111)
        self.assertEqual((result['version'], result['format']), ('1.1.1', 'image/gif'))
        self.assertEqual(result['layers'], [{'name': 'a', 'title': 'A', 'crs': ['EPSG:4326', 'EPSG:900913']}])

    def test_wfs_200(self):
        result = self.parse('wfs', WFS_200)
        self.assertEqual((result['title'], result['version'], result['format']), ('Test WFS', '2.0.0', 'application/json'))
        self.assertEqual(result['layers'][0], {'name': 'ns:parcels', 'title': 'Parcels', 'crs': ['EPSG:4258', 'EPSG:3857']})
        self.assertEqual(result['layers'][1]['crs'], [])

    def test_wfs_100(self):
        result = self.parse('wfs', WFS_100)
        self.assertEqual((result['version'], result['format']), ('1.0.0', 'GeoJSON'))
        self.assertEqual(result['layers'], [{'name': 'roads', 'title': 'roads', 'crs': ['EPSG:4326']}])

    def test_wrong_document(self):
        with self.assertRaises(ows.OwsError):
            self.parse('wfs', WMS_130)
        with self.assertRaises(ows.OwsError):
            self.parse('wms', b'<html><body>Not here</body></html>')

    def test_entity_declarations_are_refused(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><x>&b;</x>'
        with self.assertRaises(ows.OwsError):
            ows._parse_xml(bomb)
        external = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>'
        with self.assertRaises(ows.OwsError):
            ows._parse_xml(external)

    def test_service_exception_is_reported(self):
        with self.assertRaises(ows.OwsError) as cm:
            ows._raise_service_exception('text/xml', EXCEPTION)
        self.assertEqual(cm.exception.args[0], 'Услугата върна грешка: Layer not defined')
        ows._raise_service_exception('image/png', PNG)  # no error

    def test_normalize_crs(self):
        cases = {
            'EPSG:4326': 'EPSG:4326', 'urn:ogc:def:crs:EPSG::4258': 'EPSG:4258', 'urn:ogc:def:crs:EPSG:6.9:7801': 'EPSG:7801',
            'http://www.opengis.net/def/crs/EPSG/0/3857': 'EPSG:3857', 'http://www.opengis.net/gml/srs/epsg.xml#4326': 'EPSG:4326',
            'CRS:84': 'CRS:84', 'urn:ogc:def:crs:OGC:1.3:CRS84': 'CRS:84', 'AUTO:42001': None, '': None,
        }
        for name, code in cases.items():
            with self.subTest(name=name):
                self.assertEqual(ows.normalize_crs(name), code)


class StyleTests(unittest.TestCase):

    def test_defaults_are_filled_in(self):
        style = ows.normalize_style('wfs', {'strokeColor': '#FF0000', 'label': 'number', 'unknown': 1})
        self.assertEqual(style['strokeColor'], '#ff0000')
        self.assertEqual(style['label'], 'number')
        self.assertEqual(style['fillOpacity'], 0.15)
        self.assertNotIn('unknown', style)
        self.assertEqual(ows.normalize_style('wms', None), {'opacity': 1})
        self.assertEqual(ows.normalize_style('wms', {'strokeColor': '#000000', 'opacity': 0.5}), {'opacity': 0.5})

    def test_invalid_values(self):
        for style in ({'strokeColor': 'red'}, {'strokeColor': '#ff000'}, {'strokeColor': '#ff0000;x'},
                      {'strokeWidth': 11}, {'strokeWidth': -1}, {'strokeWidth': '2'}, {'strokeWidth': True},
                      {'fillOpacity': 1.5}, {'strokeDash': 'zigzag'}, {'labelBold': 'yes'}, {'label': 'x' * 300},
                      {'labelMinZoom': 23}, {'label': 5}):
            with self.subTest(style=style):
                with self.assertRaises(ows.OwsError):
                    ows.normalize_style('wfs', style)
        with self.assertRaises(ows.OwsError):
            ows.normalize_style('wfs', ['not', 'a', 'dict'])


class RequestTests(unittest.TestCase):
    """The requests built for GetMap and GetFeature (ows.fetch replaced)."""

    def setUp(self):
        self.calls = []
        self.response = ('image/png', PNG)
        original = ows.fetch
        ows.fetch = lambda url, params, max_bytes: self.calls.append((url, params)) or self.response
        self.addCleanup(setattr, ows, 'fetch', original)

    def service(self, **kw):
        return dict({'url': 'https://example.com/ows', 'layer': 'ns:parcels', 'version': '1.3.0',
                     'crs': 'EPSG:4326', 'format': 'image/png'}, **kw)

    def test_get_map_takes_only_area_and_size_from_the_browser(self):
        content_type, body = ows.get_map(self.service(), {
            'BBOX': '42.5,23.25,42.75,23.5', 'WIDTH': '256', 'HEIGHT': '200', 'LAYERS': 'secret', 'CRS': 'EPSG:1'})
        self.assertEqual((content_type, body), ('image/png', PNG))
        params = self.calls[0][1]
        self.assertEqual(params['LAYERS'], 'ns:parcels')
        self.assertEqual(params['CRS'], 'EPSG:4326')
        self.assertEqual(params['BBOX'], '42.5,23.25,42.75,23.5')
        self.assertEqual((params['WIDTH'], params['HEIGHT']), ('256', '200'))

    def test_get_map_111_uses_srs(self):
        ows.get_map(self.service(version='1.1.1'), {'BBOX': '1,2,3,4', 'WIDTH': '1', 'HEIGHT': '1'})
        self.assertIn('SRS', self.calls[0][1])
        self.assertNotIn('CRS', self.calls[0][1])

    def test_get_map_rejects_bad_requests(self):
        for query in ({'BBOX': '1,2,3', 'WIDTH': '10', 'HEIGHT': '10'}, {'BBOX': '3,2,1,4', 'WIDTH': '10', 'HEIGHT': '10'},
                      {'BBOX': 'a,b,c,d', 'WIDTH': '10', 'HEIGHT': '10'}, {'BBOX': '1,2,3,4', 'WIDTH': '5000', 'HEIGHT': '10'},
                      {'BBOX': '1,2,3,4', 'WIDTH': '0', 'HEIGHT': '10'}, {'BBOX': 'nan,2,3,4', 'WIDTH': '10', 'HEIGHT': '10'}):
            with self.subTest(query=query):
                with self.assertRaises(ows.OwsError):
                    ows.get_map(self.service(), query)

    def test_get_map_passes_only_raster_images(self):
        self.response = ('image/svg+xml', b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
        with self.assertRaises(ows.OwsError):
            ows.get_map(self.service(), {'BBOX': '1,2,3,4', 'WIDTH': '10', 'HEIGHT': '10'})

    def test_get_features_geographic_uses_gml_with_latitude_first(self):
        self.response = ('text/xml', b'<wfs:FeatureCollection/>')
        kind, _body = ows.get_features(self.service(version='2.0.0', crs='EPSG:4258', format='application/json'),
                                       {'bbox': '23.3,42.6,23.4,42.7'})
        params = self.calls[0][1]
        self.assertEqual(kind, 'xml')
        self.assertNotIn('OUTPUTFORMAT', params)
        self.assertEqual(params['SRSNAME'], 'urn:ogc:def:crs:EPSG::4258')
        self.assertEqual(params['BBOX'], '42.6,23.3,42.7,23.4,urn:ogc:def:crs:EPSG::4258')
        self.assertEqual((params['TYPENAMES'], params['COUNT']), ('ns:parcels', str(ows.MAX_FEATURES)))

    def test_get_features_projected_uses_geojson(self):
        self.response = ('application/json', GEOJSON)
        kind, _body = ows.get_features(self.service(version='2.0.0', crs='EPSG:3857', format='application/json'),
                                       {'bbox': '100,200,300,400'})
        params = self.calls[0][1]
        self.assertEqual(kind, 'json')
        self.assertEqual(params['OUTPUTFORMAT'], 'application/json')
        self.assertEqual(params['BBOX'], '100,200,300,400,EPSG:3857')

    def test_get_features_wfs_100(self):
        self.response = ('text/xml', b'<wfs:FeatureCollection/>')
        ows.get_features(self.service(version='1.0.0', crs='EPSG:4326', format=''), {'bbox': '23,42,24,43'})
        params = self.calls[0][1]
        self.assertEqual((params['TYPENAME'], params['MAXFEATURES'], params['SRSNAME']), ('ns:parcels', str(ows.MAX_FEATURES), 'EPSG:4326'))
        self.assertEqual(params['BBOX'], '23,42,24,43,EPSG:4326')


# --------------------------------------------------------------------------- API

class ServiceApiTests(ServerTestCase):
    server_env = {'NGIS_OWS_ALLOW_PRIVATE': '1'}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fake = start_fake()
        cls.base = 'http://127.0.0.1:%d' % cls.fake.server_port

    @classmethod
    def tearDownClass(cls):
        cls.fake.shutdown()
        cls.fake.server_close()
        super().tearDownClass()

    def add(self, client, **kw):
        body = dict({'kind': 'wms', 'url': self.base + '/wms', 'layer': 'roads', 'crs': 'EPSG:3857', 'title': 'Roads'}, **kw)
        return client.post('/api/projects/p-alpha/services', body)

    def test_capabilities(self):
        r = self.client('writer@test.bg').post('/api/services/capabilities', {'kind': 'wfs', 'url': self.base + '/ows?SERVICE=WMS&x=1'})
        self.assertEqual(r.status, 200, r.text)
        self.assertEqual(r.json['url'], self.base + '/ows?x=1')
        self.assertEqual(r.json['kind'], 'wfs')
        self.assertEqual([l['name'] for l in r.json['layers']], ['ns:parcels', 'ns:nocrs'])

    def test_capabilities_needs_write_access(self):
        for email, status in (('reader@test.bg', 403), (None, 401)):
            with self.subTest(email=email):
                r = self.client(email).post('/api/services/capabilities', {'kind': 'wms', 'url': self.base + '/wms'})
                self.assertEqual(r.status, status)

    def test_capabilities_errors_name_the_url_field(self):
        writer = self.client('writer@test.bg')
        r = writer.post('/api/services/capabilities', {'kind': 'wms', 'url': self.base + '/error'}, headers={'Accept-Language': 'en'})
        self.assertEqual(r.json, {'error': 'The service returned an error (HTTP 500).', 'field': 'url'})
        r = writer.post('/api/services/capabilities', {'kind': 'wcs', 'url': self.base + '/wms'})
        self.assertEqual(r.status, 400)

    def test_redirect_is_followed(self):
        r = self.client('writer@test.bg').post('/api/services/capabilities', {'kind': 'wms', 'url': self.base + '/redirect'})
        self.assertEqual(r.status, 200, r.text)

    def test_add_list_draw_and_delete(self):
        writer = self.client('writer@test.bg')
        r = self.add(writer)
        self.assertEqual(r.status, 201, r.text)
        service = r.json
        self.assertEqual((service['version'], service['format'], service['crs']), ('1.3.0', 'image/png', 'EPSG:3857'))
        self.addCleanup(writer.delete, '/api/projects/p-alpha/services/' + service['id'])

        reader = self.client('reader@test.bg')
        self.assertIn(service['id'], [s['id'] for s in reader.get('/api/projects/p-alpha/services').json])
        self.assertIn(service['id'], [s['id'] for s in reader.get('/api/projects/p-alpha').json['services']])

        FakeOws.requests.clear()
        r = reader.get('/api/projects/p-alpha/services/%s/map?SERVICE=WMS&LAYERS=secret&BBOX=1,2,3,4&WIDTH=256&HEIGHT=256&CRS=EPSG:3857'
                       % service['id'])
        self.assertEqual(r.status, 200, r.text)
        self.assertEqual((r.header('Content-Type'), r.body), ('image/png', PNG))
        self.assertEqual(FakeOws.requests[-1]['LAYERS'], 'roads')

        # The image route of a WMS service is not a WFS route and the other way round.
        self.assertEqual(reader.get('/api/projects/p-alpha/services/%s/features?bbox=1,2,3,4' % service['id']).status, 404)
        # Services belong to their project.
        self.assertEqual(reader.get('/api/projects/p-beta/services/%s/map?BBOX=1,2,3,4&WIDTH=1&HEIGHT=1' % service['id']).status, 404)

        self.assertEqual(reader.delete('/api/projects/p-alpha/services/' + service['id']).status, 403)
        self.assertEqual(writer.delete('/api/projects/p-alpha/services/' + service['id']).status, 200)
        self.assertEqual(writer.delete('/api/projects/p-alpha/services/' + service['id']).status, 404)

    def test_features_are_sent_as_attachment(self):
        writer = self.client('writer@test.bg')
        r = self.add(writer, kind='wfs', url=self.base + '/ows', layer='ns:parcels', crs='EPSG:3857', title='Parcels')
        self.assertEqual(r.status, 201, r.text)
        self.assertEqual(r.json['format'], 'application/json')
        self.addCleanup(writer.delete, '/api/projects/p-alpha/services/' + r.json['id'])

        r = writer.get('/api/projects/p-alpha/services/%s/features?bbox=100,200,300,400' % r.json['id'])
        self.assertEqual(r.status, 200, r.text)
        self.assertEqual(r.body, GEOJSON)
        self.assertEqual(r.header('Content-Type'), 'application/octet-stream')
        self.assertEqual(r.header('Content-Disposition'), 'attachment')
        self.assertEqual((r.header('X-Ngis-Format'), r.header('X-Ngis-Limit')), ('json', str(ows.MAX_FEATURES)))
        self.assertEqual(FakeOws.requests[-1]['TYPENAMES'], 'ns:parcels')

    def test_add_checks_layer_and_crs(self):
        writer = self.client('writer@test.bg')
        r = self.add(writer, layer='nope')
        self.assertEqual((r.status, r.json['field']), (400, 'layer'))
        r = self.add(writer, crs='EPSG:7801')  # offered by "parcels", not by "roads"
        self.assertEqual((r.status, r.json['field']), (400, 'crs'))
        r = self.add(writer, title='  ')
        self.assertEqual(r.status, 400)
        r = self.add(self.client('reader@test.bg'))
        self.assertEqual(r.status, 403)
        r = writer.post('/api/projects/missing/services', {'kind': 'wms', 'url': self.base + '/wms', 'layer': 'roads',
                                                           'crs': 'EPSG:3857', 'title': 'x'})
        self.assertEqual(r.status, 404)

    def test_style_is_stored_and_edited(self):
        writer = self.client('writer@test.bg')
        r = self.add(writer, kind='wfs', url=self.base + '/ows', layer='ns:parcels', crs='EPSG:3857', title='Parcels',
                     style={'strokeColor': '#FF0000', 'label': 'number'})
        self.assertEqual(r.status, 201, r.text)
        sid = r.json['id']
        self.addCleanup(writer.delete, '/api/projects/p-alpha/services/' + sid)
        self.assertEqual((r.json['style']['strokeColor'], r.json['style']['label'], r.json['style']['labelSize']),
                         ('#ff0000', 'number', 12))

        path = '/api/projects/p-alpha/services/' + sid
        r = writer.patch(path, {'style': dict(r.json['style'], fillColor='#00ff00', labelBold=True)})
        self.assertEqual(r.status, 200, r.text)
        self.assertEqual((r.json['style']['fillColor'], r.json['style']['labelBold'], r.json['title']), ('#00ff00', True, 'Parcels'))

        r = writer.patch(path, {'title': ' Renamed '})
        self.assertEqual((r.json['title'], r.json['style']['fillColor']), ('Renamed', '#00ff00'))
        listed = self.client('reader@test.bg').get('/api/projects/p-alpha').json['services']
        self.assertEqual([s['style']['fillColor'] for s in listed if s['id'] == sid], ['#00ff00'])

        for body, status in (({'style': {'strokeColor': 'javascript:alert(1)'}}, 400), ({'title': ''}, 400), ({}, 400)):
            with self.subTest(body=body):
                self.assertEqual(writer.patch(path, body).status, status)
        r = writer.patch(path, {'style': {'strokeWidth': 99}})
        self.assertEqual(r.json['field'], 'style')
        self.assertEqual(self.client('reader@test.bg').patch(path, {'title': 'x'}).status, 403)
        self.assertEqual(writer.patch('/api/projects/p-beta/services/' + sid, {'title': 'x'}).status, 404)

    def test_wms_style_keeps_only_opacity(self):
        writer = self.client('writer@test.bg')
        r = self.add(writer, style={'opacity': 0.4, 'strokeColor': '#000000'})
        self.assertEqual(r.status, 201, r.text)
        self.addCleanup(writer.delete, '/api/projects/p-alpha/services/' + r.json['id'])
        self.assertEqual(r.json['style'], {'opacity': 0.4})

    def test_attributes(self):
        writer = self.client('writer@test.bg')
        r = writer.post('/api/services/attributes', {'url': self.base + '/ows', 'layer': 'ns:parcels', 'version': '2.0.0'})
        self.assertEqual(r.status, 200, r.text)
        self.assertEqual(r.json, {'attributes': ['number', 'area']})
        self.assertEqual(FakeOws.requests[-1]['TYPENAMES'], 'ns:parcels')
        r = writer.post('/api/services/attributes', {'url': self.base + '/error', 'layer': 'x', 'version': '2.0.0'})
        self.assertEqual(r.status, 502)
        r = self.client('reader@test.bg').post('/api/services/attributes', {'url': self.base + '/ows', 'layer': 'x', 'version': '2.0.0'})
        self.assertEqual(r.status, 403)

    def test_service_errors_are_bad_gateway(self):
        writer = self.client('writer@test.bg')
        r = self.add(writer, layer='parcels', crs='EPSG:4326')
        self.addCleanup(writer.delete, '/api/projects/p-alpha/services/' + r.json['id'])
        with self.db() as conn:
            conn.execute("UPDATE services SET layer = 'missing' WHERE id = ?", (r.json['id'],))
        r = writer.get('/api/projects/p-alpha/services/%s/map?BBOX=1,2,3,4&WIDTH=10&HEIGHT=10' % r.json['id'],
                       headers={'Accept-Language': 'en'})
        self.assertEqual(r.status, 502)
        self.assertEqual(r.json['error'], 'The service returned an error: Layer not defined')

    def test_services_go_with_their_project(self):
        admin = self.client('admin@test.bg')
        pid = admin.post('/api/projects', {'name': 'Ows-test', 'year': '2024'}).json['id']
        r = admin.post('/api/projects/%s/services' % pid, {'kind': 'wms', 'url': self.base + '/wms', 'layer': 'roads',
                                                           'crs': 'EPSG:3857', 'title': 'Roads'})
        self.assertEqual(r.status, 201, r.text)
        self.assertEqual(admin.delete('/api/projects/' + pid).status, 200)
        with self.db() as conn:
            self.assertIsNone(conn.execute('SELECT id FROM services WHERE id = ?', (r.json['id'],)).fetchone())


class PrivateServiceTests(ServerTestCase):
    """Without NGIS_OWS_ALLOW_PRIVATE the server does not reach the local network."""

    def test_private_and_http_addresses_are_refused(self):
        writer = self.client('writer@test.bg')
        for url, message in (('http://127.0.0.1:9/wms', 'The service address must start with https://'),
                             ('https://127.0.0.1:9/wms', 'The service address is in a private network and cannot be used.'),
                             ('https://localhost/wms', 'The service address is in a private network and cannot be used.')):
            with self.subTest(url=url):
                r = writer.post('/api/services/capabilities', {'kind': 'wms', 'url': url}, headers={'Accept-Language': 'en'})
                self.assertEqual(r.json, {'error': message, 'field': 'url'})


class MigrationTests(unittest.TestCase):

    def test_style_column_is_added_to_an_existing_table(self):
        import os
        import sqlite3
        import tempfile
        import db
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'old.db')
            conn = sqlite3.connect(path)
            conn.executescript('''
                CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, year TEXT NOT NULL,
                                       created_at TEXT NOT NULL DEFAULT (datetime('now')));
                CREATE TABLE services (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
                                       url TEXT NOT NULL, layer TEXT NOT NULL, version TEXT NOT NULL, crs TEXT NOT NULL,
                                       format TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT (datetime('now')));
                INSERT INTO projects (id, name, year) VALUES ('p', 'P', '2024');
                INSERT INTO services (id, project_id, kind, title, url, layer, version, crs)
                VALUES ('s', 'p', 'wfs', 'S', 'https://example.com/', 'l', '2.0.0', 'EPSG:4326');''')
            conn.commit()
            conn.close()
            conn = db.init_db(path)
            self.assertEqual(conn.execute("SELECT style FROM services WHERE id = 's'").fetchone()[0], '{}')
            conn.close()
            db.init_db(path).close()  # a second start changes nothing


if __name__ == '__main__':
    unittest.main()
