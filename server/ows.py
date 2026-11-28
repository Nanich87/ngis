"""WMS and WFS services: reading their capabilities and fetching maps and features through the server.

The browser never talks to the services directly. The server asks them on its behalf, so services
without CORS work and the Content-Security-Policy stays strict. Because the server sits inside a
private network, it only connects to public addresses over https; every address a host name
resolves to is checked, the connection goes to the checked address (no second DNS lookup), and
redirects are checked the same way. NGIS_OWS_ALLOW_PRIVATE=1 lifts both rules (http and private
addresses), for services in the local network and for tests.
"""
import http.client
import ipaddress
import os
import re
import socket
import ssl
import xml.etree.ElementTree as ET
import xml.parsers.expat
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from i18n import _

KINDS = ('wms', 'wfs')
TIMEOUT = 20                       # seconds per network operation
MAX_REDIRECTS = 3
MAX_CAPABILITIES = 10 * 1024 * 1024
MAX_IMAGE = 16 * 1024 * 1024
MAX_FEATURES_BYTES = 32 * 1024 * 1024
MAX_FEATURES = 2000                # features per WFS request
MAX_IMAGE_SIZE = 4096              # pixels per side of a WMS image
MAX_LAYERS = 2000                  # layers listed from one capabilities document
MAX_URL = 2048

ALLOW_PRIVATE = os.environ.get('NGIS_OWS_ALLOW_PRIVATE') == '1'

# Parameters the server sets itself; any of them in the service address is dropped.
OWS_PARAMS = {
    'service', 'request', 'version', 'layers', 'layer', 'styles', 'crs', 'srs', 'bbox', 'width', 'height',
    'format', 'transparent', 'typename', 'typenames', 'srsname', 'count', 'maxfeatures', 'outputformat',
}

# Geographic systems whose EPSG axis order is latitude, longitude.
LAT_LON = {'EPSG:4326', 'EPSG:4258'}

# Image types the WMS proxy passes on, by their first bytes. SVG is not among them: it can carry scripts.
IMAGE_SIGNATURES = (
    (b'\x89PNG\r\n\x1a\n', 'image/png'),
    (b'\xff\xd8\xff', 'image/jpeg'),
    (b'GIF87a', 'image/gif'),
    (b'GIF89a', 'image/gif'),
)

CRS_CODE = re.compile(r'(?:EPSG:(?:[\d.]*:)?|/EPSG/\d+/|#)(\d{3,6})$', re.IGNORECASE)
CRS_FIELD = re.compile(r'(EPSG:\d{3,6}|CRS:84)')


class OwsError(ValueError):
    """A message for the user (an i18n Message)."""


# --------------------------------------------------------------------------- addresses

def check_url(url):
    """The service address, stripped of OGC parameters; raises OwsError if it may not be used."""
    url = (url or '').strip()
    if not url or len(url) > MAX_URL or any(c.isspace() for c in url):
        raise OwsError(_('Невалиден адрес на услугата.'))
    parts = urlsplit(url)
    schemes = ('https', 'http') if ALLOW_PRIVATE else ('https',)
    if parts.scheme.lower() not in schemes:
        raise OwsError(_('Адресът на услугата трябва да започва с https://'))
    try:
        port = parts.port
    except ValueError:
        port = -1
    if not parts.hostname or parts.username is not None or parts.password is not None or port == 0 or port == -1:
        raise OwsError(_('Невалиден адрес на услугата.'))
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in OWS_PARAMS]
    return urlunsplit((parts.scheme.lower(), parts.netloc, parts.path or '/', urlencode(query), ''))


def _allowed_address(address):
    ip = ipaddress.ip_address(address.split('%')[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ALLOW_PRIVATE or (ip.is_global and not ip.is_multicast)


class _PinnedConnection(http.client.HTTPConnection):
    """HTTP(S) connection to an address checked beforehand; TLS still verifies the host name."""

    def __init__(self, host, port, address, tls):
        super().__init__(host, port, timeout=TIMEOUT)
        self.address = address
        self.tls = tls
        self.default_port = 443 if tls else 80  # Host header without the port, as clients send it

    def connect(self):
        sock = socket.create_connection((self.address, self.port), self.timeout)
        if self.tls:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
        self.sock = sock


def _get_once(url, max_bytes):
    parts = urlsplit(url)
    tls = parts.scheme == 'https'
    port = parts.port or (443 if tls else 80)
    try:
        infos = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise OwsError(_('Сървърът на услугата не е намерен.'))
    addresses = [info[4][0] for info in infos]
    if not addresses or not all(_allowed_address(a) for a in addresses):
        raise OwsError(_('Адресът на услугата е във вътрешна мрежа и не може да се използва.'))
    conn = _PinnedConnection(parts.hostname, port, addresses[0], tls)
    try:
        path = urlunsplit(('', '', parts.path or '/', parts.query, ''))
        conn.request('GET', path, headers={'User-Agent': 'nGIS', 'Accept': '*/*'})
        response = conn.getresponse()
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise OwsError(_('Отговорът на услугата е твърде голям.'))
        return response.status, response.getheader('Location'), response.getheader('Content-Type') or '', body
    except ssl.SSLError:
        raise OwsError(_('Сертификатът на услугата не е валиден.'))
    except (socket.timeout, TimeoutError):
        raise OwsError(_('Услугата не отговори навреме.'))
    except (OSError, http.client.HTTPException):
        raise OwsError(_('Няма връзка с услугата.'))
    finally:
        conn.close()


def fetch(url, params, max_bytes):
    """GET url + params -> (content type, body). Follows a few redirects, checking each address."""
    split = urlsplit(url)
    query = urlencode(parse_qsl(split.query, keep_blank_values=True) + list(params.items()))
    target = urlunsplit((split.scheme, split.netloc, split.path, query, ''))
    for _attempt in range(MAX_REDIRECTS + 1):
        status, location, content_type, body = _get_once(target, max_bytes)
        if status in (301, 302, 303, 307, 308) and location:
            target = urljoin(target, location)
            check_url(target)  # scheme and form; the address is checked on the next request
            continue
        if status != 200:
            raise OwsError(_('Услугата върна грешка (HTTP {status}).', status=status))
        _raise_service_exception(content_type, body)
        return content_type.split(';')[0].strip().lower(), body
    raise OwsError(_('Услугата пренасочва твърде много пъти.'))


# --------------------------------------------------------------------------- XML

def _parse_xml(body):
    """ElementTree root; entity declarations (billion laughs) are refused. A DOCTYPE is allowed:
    WMS 1.1.1 capabilities have one. External DTDs and entities are never loaded."""
    def refuse(*args):
        raise OwsError(_('Отговорът на услугата съдържа XML декларации, които не се поддържат.'))

    checker = xml.parsers.expat.ParserCreate()
    checker.EntityDeclHandler = refuse
    checker.UnparsedEntityDeclHandler = refuse
    try:
        checker.Parse(body, True)
        return ET.fromstring(body)
    except OwsError:
        raise
    except (xml.parsers.expat.ExpatError, ET.ParseError, ValueError):
        raise OwsError(_('Отговорът на услугата не е валиден XML.'))


def _local(tag):
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ''


def _children(element, name):
    return [c for c in element if _local(c.tag) == name]


def _child(element, name):
    found = _children(element, name)
    return found[0] if found else None


def _text(element, name):
    child = _child(element, name) if element is not None else None
    return (child.text or '').strip() if child is not None else ''


def _descendants(element, name):
    return [e for e in element.iter() if _local(e.tag) == name]


def _raise_service_exception(content_type, body):
    """OGC services report errors as XML with status 200."""
    if 'xml' not in content_type and not body.lstrip()[:5] == b'<?xml':
        return
    if not re.search(rb'<(?:\w+:)?(?:ServiceExceptionReport|ExceptionReport)\b', body[:4096]):
        return
    try:
        root = _parse_xml(body)
        texts = [' '.join(e.text.split()) for e in root.iter() if _local(e.tag) in ('ServiceException', 'ExceptionText') and e.text]
    except OwsError:
        texts = []
    detail = '; '.join(t for t in texts if t)[:300]
    if detail:
        raise OwsError(_('Услугата върна грешка: {detail}', detail=detail))
    raise OwsError(_('Услугата върна грешка.'))


# --------------------------------------------------------------------------- capabilities

def normalize_crs(name):
    """'urn:ogc:def:crs:EPSG::4258', 'http://www.opengis.net/def/crs/EPSG/0/4258', 'EPSG:4258' -> 'EPSG:4258';
    CRS84 forms -> 'CRS:84'; anything else -> None."""
    text = (name or '').strip()
    if re.search(r'CRS:?84$', text, re.IGNORECASE):
        return 'CRS:84'
    match = CRS_CODE.search(text)
    return 'EPSG:' + match.group(1) if match else None


def _crs_list(names):
    result = []
    for name in names:
        for part in (name or '').split():
            code = normalize_crs(part)
            if code and code not in result:
                result.append(code)
    return result


def _wms_capabilities(root):
    if _local(root.tag) not in ('WMS_Capabilities', 'WMT_MS_Capabilities'):
        raise OwsError(_('Отговорът не е описание на WMS услуга.'))
    capability = _child(root, 'Capability')
    if capability is None:
        raise OwsError(_('Отговорът не е описание на WMS услуга.'))
    layers = []

    def walk(element, inherited):
        crs = inherited + [c for c in _crs_list(e.text for e in _children(element, 'CRS') + _children(element, 'SRS'))
                           if c not in inherited]
        name = _text(element, 'Name')
        if name and len(layers) < MAX_LAYERS:
            layers.append({'name': name, 'title': _text(element, 'Title') or name, 'crs': crs})
        for child in _children(element, 'Layer'):
            walk(child, crs)

    for top in _children(capability, 'Layer'):
        walk(top, [])
    request = _child(capability, 'Request')
    get_map = _child(request, 'GetMap') if request is not None else None
    formats = [(f.text or '').strip() for f in _children(get_map, 'Format')] if get_map is not None else []
    image_format = next((f for f in ('image/png', 'image/jpeg', 'image/gif') if f in formats), 'image/png')
    return {'title': _text(_child(root, 'Service'), 'Title'), 'version': root.get('version') or '1.3.0',
            'format': image_format, 'layers': layers}


def _wfs_capabilities(root):
    if _local(root.tag) != 'WFS_Capabilities':
        raise OwsError(_('Отговорът не е описание на WFS услуга.'))
    layers = []
    for feature_type in _descendants(root, 'FeatureType'):
        name = _text(feature_type, 'Name')
        if name and len(layers) < MAX_LAYERS:
            crs = _crs_list(e.text for e in feature_type if _local(e.tag) in (
                'DefaultCRS', 'DefaultSRS', 'SRS', 'OtherCRS', 'OtherSRS'))
            layers.append({'name': name, 'title': _text(feature_type, 'Title') or name, 'crs': crs})
    formats = []
    for operation in _descendants(root, 'Operation'):
        if operation.get('name') == 'GetFeature':
            for parameter in _children(operation, 'Parameter'):
                if (parameter.get('name') or '').lower() == 'outputformat':
                    formats += [(v.text or '').strip() for v in _descendants(parameter, 'Value')]
    for result_format in _descendants(root, 'ResultFormat'):  # WFS 1.0.0
        formats += [_local(f.tag) for f in result_format]
    json_format = next((f for f in formats if f.lower() in ('application/json', 'application/geo+json', 'json', 'geojson')), '')
    version = root.get('version') or '2.0.0'
    identification = _child(root, 'ServiceIdentification')
    if identification is None:
        identification = _child(root, 'Service')
    return {'title': _text(identification, 'Title'),
            'version': version, 'format': json_format, 'layers': layers}


def capabilities(kind, url):
    """{'title', 'version', 'format', 'layers': [{'name', 'title', 'crs': [...]}]} of a service."""
    url = check_url(url)
    _content_type, body = fetch(url, {'SERVICE': kind.upper(), 'REQUEST': 'GetCapabilities'}, MAX_CAPABILITIES)
    root = _parse_xml(body)
    result = _wms_capabilities(root) if kind == 'wms' else _wfs_capabilities(root)
    if not result['layers']:
        raise OwsError(_('Услугата няма слоеве.'))
    return result


# --------------------------------------------------------------------------- attributes

WFS_VERSIONS = ('1.0.0', '1.1.0', '2.0.0')


def attributes(url, layer, version):
    """Names of a WFS layer's attributes (geometry left out), from DescribeFeatureType."""
    url = check_url(url)
    if version not in WFS_VERSIONS:
        version = '2.0.0'
    params = {'SERVICE': 'WFS', 'REQUEST': 'DescribeFeatureType', 'VERSION': version,
              'TYPENAMES' if version >= '2' else 'TYPENAME': layer}
    _content_type, body = fetch(url, params, MAX_CAPABILITIES)
    root = _parse_xml(body)
    if _local(root.tag) != 'schema':
        raise OwsError(_('Услугата не върна описание на атрибутите.'))
    names = []
    for complex_type in _descendants(root, 'complexType'):
        for element in _descendants(complex_type, 'element'):
            name = element.get('name')
            kind = (element.get('type') or '').split(':')[-1]
            if name and not kind.endswith('PropertyType') and name not in names and len(names) < MAX_LAYERS:
                names.append(name)
    return names


# --------------------------------------------------------------------------- styles

COLOR = re.compile(r'#[0-9a-fA-F]{6}')
DASHES = ('solid', 'dash', 'dot')

# How WFS features and WMS images are drawn; the map turns these into OpenLayers styles.
STYLE_FIELDS = {
    'wfs': {
        'strokeColor': ('color', '#ffcc00'),
        'strokeWidth': ('number', 1.5, 0, 10),
        'strokeDash': ('choice', 'solid', DASHES),
        'fillColor': ('color', '#ffcc00'),
        'fillOpacity': ('number', 0.15, 0, 1),
        'pointRadius': ('number', 5, 1, 20),
        'label': ('text', '', 255),            # attribute shown as a label; '' = no labels
        'labelColor': ('color', '#ffffff'),
        'labelSize': ('number', 12, 6, 32),
        'labelBold': ('bool', False),
        'labelHalo': ('bool', True),
        'labelHaloColor': ('color', '#000000'),
        'labelMinZoom': ('number', 16, 0, 22),  # labels from this zoom level on
        'declutter': ('bool', True),             # hide labels that overlap
        'opacity': ('number', 1, 0, 1),
    },
    'wms': {
        'opacity': ('number', 1, 0, 1),
    },
}


def normalize_style(kind, value):
    """A complete style for the kind: missing fields get their defaults, unknown ones are dropped.
    Raises OwsError on an invalid value."""
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise OwsError(_('Невалидна стойност: {name}', name='style'))
    style = {}
    for name, spec in STYLE_FIELDS[kind].items():
        kind_of, default = spec[0], spec[1]
        given = value.get(name, default)
        if kind_of == 'color':
            ok = isinstance(given, str) and COLOR.fullmatch(given)
            given = given.lower() if ok else given
        elif kind_of == 'number':
            ok = isinstance(given, (int, float)) and not isinstance(given, bool) and spec[2] <= given <= spec[3]
        elif kind_of == 'choice':
            ok = given in spec[2]
        elif kind_of == 'text':
            ok = isinstance(given, str) and len(given) <= spec[2]
        else:
            ok = isinstance(given, bool)
        if not ok:
            raise OwsError(_('Невалидна стойност: {name}', name='style.' + name))
        style[name] = given
    return style


# --------------------------------------------------------------------------- maps and features

def parse_bbox(value):
    try:
        bbox = [float(v) for v in (value or '').split(',')[:4]]
    except ValueError:
        bbox = []
    if len(bbox) != 4 or not all(abs(v) < 1e9 for v in bbox) or bbox[0] > bbox[2] or bbox[1] > bbox[3]:
        raise OwsError(_('Невалидна стойност: {name}', name='bbox'))
    return bbox


def _number(value):
    return repr(float(value)) if not float(value).is_integer() else str(int(value))


def get_map(service, query):
    """WMS GetMap of the stored layer -> (content type, image). From the browser only the area and
    the size are taken; the rest of the request comes from the stored service."""
    bbox = parse_bbox(query.get('BBOX'))  # in the order of the CRS axes, as OpenLayers sends it
    try:
        width, height = int(query.get('WIDTH', '')), int(query.get('HEIGHT', ''))
    except ValueError:
        width = height = 0
    if not (0 < width <= MAX_IMAGE_SIZE and 0 < height <= MAX_IMAGE_SIZE):
        raise OwsError(_('Невалидна стойност: {name}', name='size'))
    version = service['version']
    params = {
        'SERVICE': 'WMS', 'REQUEST': 'GetMap', 'VERSION': version, 'LAYERS': service['layer'], 'STYLES': '',
        'CRS' if version >= '1.3' else 'SRS': service['crs'], 'BBOX': ','.join(_number(v) for v in bbox),
        'WIDTH': str(width), 'HEIGHT': str(height), 'FORMAT': service['format'] or 'image/png', 'TRANSPARENT': 'TRUE',
    }
    _content_type, body = fetch(service['url'], params, MAX_IMAGE)
    for signature, image_type in IMAGE_SIGNATURES:
        if body.startswith(signature):
            return image_type, body
    raise OwsError(_('Услугата не върна изображение.'))


def _srs_name(crs, version, short):
    if crs == 'CRS:84':
        return 'CRS:84' if short or version < '1.1' else 'urn:ogc:def:crs:OGC:1.3:CRS84'
    if short or version < '1.1':
        return crs
    return 'urn:ogc:def:crs:EPSG::' + crs.split(':')[1]


def get_features(service, query):
    """WFS GetFeature of the stored layer in an area -> ('json' or 'xml', body).

    bbox comes in easting, northing order in the stored CRS. Axis order is where services differ
    most: some return GeoJSON in latitude, longitude order. So GeoJSON is used only for systems in
    x, y order (Web Mercator, projected), and geographic systems are read as GML 3 with URN names,
    whose axis order is defined (latitude first) and which OpenLayers reads accordingly."""
    bbox = parse_bbox(query.get('bbox'))
    version = service['version']
    crs = service['crs']
    as_json = bool(service['format']) and crs not in LAT_LON and crs != 'CRS:84'
    srs_name = _srs_name(crs, version, as_json)
    if not as_json and version >= '1.1' and crs in LAT_LON:
        bbox = [bbox[1], bbox[0], bbox[3], bbox[2]]
    params = {
        'SERVICE': 'WFS', 'REQUEST': 'GetFeature', 'VERSION': version,
        'TYPENAMES' if version >= '2' else 'TYPENAME': service['layer'],
        'SRSNAME': srs_name, 'BBOX': ','.join(_number(v) for v in bbox) + ',' + srs_name,
        'COUNT' if version >= '2' else 'MAXFEATURES': str(MAX_FEATURES),
    }
    if as_json:
        params['OUTPUTFORMAT'] = service['format']
    content_type, body = fetch(service['url'], params, MAX_FEATURES_BYTES)
    text = body.lstrip()[:1]
    if text in (b'{', b'['):
        return 'json', body
    if text == b'<' or 'xml' in content_type:
        return 'xml', body
    raise OwsError(_('Услугата не върна геообекти.'))
