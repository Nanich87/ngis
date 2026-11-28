'use strict';

let map = (function () {

    // ------------------------------------------------------------------ base maps

    const ESRI_ATTRIBUTION = 'Tiles &copy; <a href="https://www.esri.com/" target="_blank" rel="noopener">Esri</a>, Maxar, Earthstar Geographics';

    // Labels are translated where they are shown (i18n.t).
    const BASE_MAPS = [
        { id: 'osm', label: 'Карта', title: 'OpenStreetMap' },
        { id: 'satellite', label: 'Сателит', title: 'Сателитна (Esri World Imagery)' },
        { id: 'satellite-labels', label: 'Хибрид', title: 'Сателитна с граници и надписи' }
    ];

    function esriLayer(service) {
        return new ol.layer.Tile({
            preload: Infinity,
            source: new ol.source.XYZ({
                url: 'https://server.arcgisonline.com/ArcGIS/rest/services/' + service + '/MapServer/tile/{z}/{y}/{x}',
                attributions: ESRI_ATTRIBUTION,
                maxZoom: 19
            })
        });
    }

    function createBaseLayers() {
        let osm = new ol.layer.Tile({ source: new ol.source.OSM() });
        let imagery = esriLayer('World_Imagery');
        let labels = esriLayer('Reference/World_Boundaries_and_Places');

        return {
            all: [osm, imagery, labels],
            byId: {
                'osm': [osm],
                'satellite': [imagery],
                'satellite-labels': [imagery, labels]
            }
        };
    }

    // OpenLayers 7+ exposes the default controls as ol.control.defaults.defaults().
    function defaultControls() {
        let factory = typeof ol.control.defaults === 'function' ? ol.control.defaults : ol.control.defaults.defaults;

        return factory({ attributionOptions: { collapsible: true } });
    }

    // Font Awesome icons instead of the Unicode arrows, which many fonts lack.
    function fullScreenControl() {
        function icon(code) {
            let span = document.createElement('span');
            span.className = 'fa';
            span.textContent = code;

            return span;
        }

        return new ol.control.FullScreen({
            label: icon('\uf065'),
            labelActive: icon('\uf066'),
            tipLabel: i18n.t('Цял екран')
        });
    }

    // ------------------------------------------------------------------ styles

    const FONT = '"Roboto", "Helvetica Neue", Arial, sans-serif';

    function stroke(color, width, lineDash) {
        return new ol.style.Stroke({ color: color, width: width, lineDash: lineDash });
    }

    function fill(color) {
        return new ol.style.Fill({ color: color });
    }

    function circle(radius, strokeColor, strokeWidth, fillColor) {
        return new ol.style.Circle({
            radius: radius,
            stroke: stroke(strokeColor, strokeWidth),
            fill: fillColor ? fill(fillColor) : undefined
        });
    }

    function label(text, color, haloColor, size, weight, offsetX, offsetY) {
        return new ol.style.Text({
            text: text || '',
            font: weight + ' ' + size + 'px ' + FONT,
            fill: fill(color),
            stroke: haloColor ? stroke(haloColor, 3) : undefined,
            offsetX: offsetX || 0,
            offsetY: offsetY || 0
        });
    }

    // Last part of a CAD identifier: district 00833.502 -> 502, parcel 00833.502.10 -> 10,
    // building 00833.502.10.1 -> 1.
    const CAD_NUMBER_RESOLUTION = 0.65;   // parcel and building numbers from zoom 18

    function cadNumber(feature) {
        return String(feature.get('identifier') || '').split('.').pop();
    }

    const GPX_NAME_RESOLUTION = 10;       // GPX waypoint names from about zoom 14

    // Legend metadata + style for every known "<geometry>:<type>" combination; labels are translated
    // where they are shown (i18n.t).
    // swatch: { shape: 'point'|'line'|'polygon'|'text', stroke, fill, dash, width, radius }
    const STYLE_DEFS = {
        'Point:default': {
            label: 'Точка',
            swatch: { shape: 'point', stroke: 'red', fill: 'white', radius: 5 },
            style: () => new ol.style.Style({ image: circle(5, 'red', 1, 'white') })
        },
        'Point:overpass': {
            label: 'Надлез',
            swatch: { shape: 'point', stroke: 'red', fill: 'white', radius: 6, width: 2 },
            style: f => [
                new ol.style.Style({ image: circle(7, 'red', 2, 'white') }),
                new ol.style.Style({ text: label(f.get('intersection_number'), 'white', 'red', 14, 'bold', 15, -15) }),
                new ol.style.Style({ text: label(f.get('railroad_station'), 'white', 'black', 13, 'normal', 15, 20) })
            ]
        },
        'Point:underpass': {
            label: 'Подлез',
            swatch: { shape: 'point', stroke: 'blue', fill: 'white', radius: 6, width: 2 },
            style: f => [
                new ol.style.Style({ image: circle(7, 'blue', 2, 'white') }),
                new ol.style.Style({ text: label(f.get('intersection_number'), 'white', 'blue', 14, 'bold', 15, -15) }),
                new ol.style.Style({ text: label(f.get('railroad_station'), 'white', 'black', 13, 'normal', 15, 20) })
            ]
        },
        'Point:r-prop-text-private': {
            label: 'Надпис – частен имот',
            swatch: { shape: 'text', fill: 'blue' },
            style: (f, res) => new ol.style.Style({ text: label(res < 0.5 ? f.get('text') : '', 'blue', null, 14, 'normal') })
        },
        'Point:r-prop-text-public': {
            label: 'Надпис – публичен имот',
            swatch: { shape: 'text', fill: 'red' },
            style: (f, res) => new ol.style.Style({ text: label(res < 0.5 ? f.get('text') : '', 'red', null, 14, 'normal') })
        },
        'Point:r-zone-text': {
            label: 'Зона',
            swatch: { shape: 'point', stroke: 'red', radius: 7 },
            style: f => new ol.style.Style({
                image: circle(20, 'red', 1),
                text: label(f.get('text'), 'red', null, 20, 'normal')
            })
        },
        'Point:r-strt-node-text': {
            label: 'Надпис – възел',
            swatch: { shape: 'text', fill: 'red' },
            style: (f, res) => new ol.style.Style({ text: label(res < 0.5 ? f.get('text') : '', 'red', null, 12, 'normal') })
        },
        'Point:r-strt-node': {
            label: 'Възел',
            swatch: { shape: 'point', stroke: 'red', radius: 3 },
            style: () => new ol.style.Style({ image: circle(3, 'red', 1) })
        },
        'LineString:default': {
            label: 'Линия',
            swatch: { shape: 'line', stroke: 'green', width: 1.5 },
            style: () => new ol.style.Style({ stroke: stroke('green', 1.5) })
        },
        'LineString:axis': {
            label: 'Ос',
            swatch: { shape: 'line', stroke: 'red', width: 2 },
            style: () => new ol.style.Style({ stroke: stroke('red', 2) })
        },
        'LineString:r-strt-axis': {
            label: 'Ос на улица',
            swatch: { shape: 'line', stroke: 'red', width: 1, dash: '8 3 0 3' },
            style: () => new ol.style.Style({ stroke: stroke('red', 1, [30, 10, 0, 10]) })
        },
        'LineString:r-prop-line-private': {
            label: 'Граница – частен имот',
            swatch: { shape: 'line', stroke: 'blue', width: 1.5 },
            style: () => new ol.style.Style({ stroke: stroke('blue', 1.5) })
        },
        'LineString:r-prop-line-public': {
            label: 'Граница – публичен имот',
            swatch: { shape: 'line', stroke: 'red', width: 1.5 },
            style: () => new ol.style.Style({ stroke: stroke('red', 1.5) })
        },
        'LineString:r-prop-strt-line': {
            label: 'Улична регулация',
            swatch: { shape: 'line', stroke: 'red', width: 3 },
            style: () => new ol.style.Style({ stroke: stroke('red', 3) })
        },
        'LineString:r-prop-strt-line-bldg': {
            label: 'Улична регулация (застроена)',
            swatch: { shape: 'line', stroke: 'red', width: 3, dash: '8 3' },
            style: () => new ol.style.Style({ stroke: stroke('red', 3, [30, 10]) })
        },
        'LineString:r-curb-line': {
            label: 'Бордюр',
            swatch: { shape: 'line', stroke: 'blue', width: 1 },
            style: () => new ol.style.Style({ stroke: stroke('blue', 1) })
        },
        'LineString:r-curb-line-bldg': {
            label: 'Бордюр (застроен)',
            swatch: { shape: 'line', stroke: 'blue', width: 1, dash: '8 3' },
            style: () => new ol.style.Style({ stroke: stroke('blue', 1, [30, 10]) })
        },
        'MultiLineString:default': {
            label: 'Линии',
            swatch: { shape: 'line', stroke: 'green', width: 1.5 },
            style: () => new ol.style.Style({ stroke: stroke('green', 1.5) })
        },
        'MultiPoint:default': {
            label: 'Точки',
            swatch: { shape: 'point', stroke: 'red', fill: 'white', radius: 5 },
            style: () => new ol.style.Style({ image: circle(5, 'red', 1, 'white') })
        },
        'Polygon:default': {
            label: 'Площ',
            swatch: { shape: 'polygon', stroke: 'blue', fill: 'rgba(0, 0, 255, 0.15)', dash: '3 2', width: 2 },
            style: () => new ol.style.Style({ stroke: stroke('blue', 3, [4]), fill: fill('rgba(0, 0, 255, 0.1)') })
        },
        'Polygon:building': {
            label: 'Сграда',
            swatch: { shape: 'polygon', stroke: 'red', fill: 'rgba(0, 0, 255, 0.15)', dash: '3 2', width: 2 },
            style: () => new ol.style.Style({ stroke: stroke('red', 3, [4]), fill: fill('rgba(0, 0, 255, 0.1)') })
        },
        // Cadastral exchange format (CAD) contours, see server/cad.py.
        'Polygon:cad-territory': {
            label: 'Землище',
            swatch: { shape: 'polygon', stroke: '#e040fb', fill: 'none', dash: '6 3', width: 2 },
            style: () => new ol.style.Style({ stroke: stroke('#e040fb', 3, [12, 6]) })
        },
        'Polygon:cad-district': {
            label: 'Кадастрален район',
            swatch: { shape: 'polygon', stroke: '#ff9800', fill: 'none', width: 2 },
            style: (f, res) => new ol.style.Style({
                stroke: stroke('#ff9800', 2),
                // District number (e.g. 502) from about zoom 12, until parcel numbers take over.
                text: res < 40 && res >= CAD_NUMBER_RESOLUTION ? label(cadNumber(f), 'white', '#e65100', 14, 'bold') : undefined
            })
        },
        'Polygon:cad-parcel': {
            label: 'Поземлен имот',
            maxResolution: 5,     // m/pixel (≈ zoom 15): hidden when zoomed further out
            swatch: { shape: 'polygon', stroke: '#ffd600', fill: 'rgba(255, 214, 0, 0.15)', width: 1 },
            style: (f, res) => new ol.style.Style({
                stroke: stroke('#ffd600', 1),
                fill: fill('rgba(255, 214, 0, 0.08)'),
                // Parcel number once zoomed in.
                text: res < CAD_NUMBER_RESOLUTION ? label(cadNumber(f), 'black', 'rgba(255, 214, 0, 0.9)', 12, 'normal') : undefined
            })
        },
        'Polygon:cad-building': {
            label: 'Сграда',
            maxResolution: 1.5,   // ≈ zoom 17
            swatch: { shape: 'polygon', stroke: '#ff1744', fill: 'rgba(255, 23, 68, 0.35)', width: 1 },
            style: (f, res) => new ol.style.Style({
                stroke: stroke('#ff1744', 1),
                fill: fill('rgba(255, 23, 68, 0.3)'),
                // Building number within its parcel; hidden by OpenLayers when it does not fit inside.
                text: res < CAD_NUMBER_RESOLUTION ? label(cadNumber(f), 'white', '#d50000', 11, 'normal') : undefined
            })
        },
        'Polygon:cad-contour': {
            label: 'Кадастрален контур',
            swatch: { shape: 'polygon', stroke: '#00e5ff', fill: 'rgba(0, 229, 255, 0.15)', width: 1 },
            style: () => new ol.style.Style({ stroke: stroke('#00e5ff', 1), fill: fill('rgba(0, 229, 255, 0.08)') })
        },
        // GPX files, see server/gpx.py.
        'Point:gpx-waypoint': {
            label: 'GPS точка',
            swatch: { shape: 'point', stroke: '#6a1b9a', fill: '#ce93d8', radius: 5, width: 2 },
            style: (f, res) => new ol.style.Style({
                image: circle(5, '#6a1b9a', 2, '#ce93d8'),
                text: res < GPX_NAME_RESOLUTION ? label(f.get('name'), '#4a148c', 'white', 12, 'bold', 0, -14) : undefined
            })
        },
        'LineString:gpx-route': {
            label: 'GPS маршрут',
            swatch: { shape: 'line', stroke: '#2962ff', width: 3, dash: '8 4' },
            style: () => new ol.style.Style({ stroke: stroke('#2962ff', 3, [12, 6]) })
        },
        'LineString:gpx-track': {
            label: 'GPS трасе',
            swatch: { shape: 'line', stroke: '#d500f9', width: 3 },
            style: () => [
                new ol.style.Style({ stroke: stroke('white', 5) }),
                new ol.style.Style({ stroke: stroke('#d500f9', 3) })
            ]
        },
        'MultiPolygon:default': {
            label: 'Площи',
            swatch: { shape: 'polygon', stroke: 'yellow', fill: 'rgba(255, 255, 0, 0.15)', width: 1 },
            style: () => new ol.style.Style({ stroke: stroke('yellow', 1), fill: fill('rgba(255, 255, 0, 0.1)') })
        },
        'GeometryCollection:default': {
            label: 'Смесена геометрия',
            swatch: { shape: 'polygon', stroke: 'magenta', fill: 'rgba(255, 0, 255, 0.3)', width: 2 },
            style: () => new ol.style.Style({
                stroke: stroke('magenta', 2),
                fill: fill('rgba(255, 0, 255, 0.3)'),
                image: circle(10, 'magenta', 1)
            })
        }
    };

    STYLE_DEFS['MultiLineString:gpx-track'] = STYLE_DEFS['LineString:gpx-track'];

    ['cad-territory', 'cad-district', 'cad-parcel', 'cad-building', 'cad-contour'].forEach(function (type) {
        STYLE_DEFS['MultiPolygon:' + type] = STYLE_DEFS['Polygon:' + type];
    });

    function featureKey(feature) {
        let geometryType = feature.getGeometry() ? feature.getGeometry().getType() : 'GeometryCollection';
        let type = feature.get('type');
        let key = geometryType + ':' + (type !== undefined ? type : 'default');

        // Unknown types fall back to the default style of their geometry.
        return STYLE_DEFS[key] ? key : geometryType + ':default';
    }

    // Types with maxResolution are not drawn (nor clickable) when zoomed out further.
    function hiddenAt(def, resolution) {
        return Boolean(def.maxResolution && resolution > def.maxResolution);
    }

    function styleFunction(feature, resolution) {
        let def = STYLE_DEFS[featureKey(feature)] || STYLE_DEFS['GeometryCollection:default'];

        return hiddenAt(def, resolution) ? null : def.style(feature, resolution);
    }

    // ------------------------------------------------------------------ map state

    let olMap = null;
    let baseLayers = null;
    let overlay = null;
    let dataLayers = {};      // id -> ol.layer.Vector, or ol.layer.Image for WMS
    let changeListeners = [];

    function init(options) {
        options = options || {};

        baseLayers = createBaseLayers();
        dataLayers = {};
        changeListeners = [];

        olMap = new ol.Map({
            layers: baseLayers.all.slice(),
            target: options.target || 'map',
            controls: defaultControls().extend([
                fullScreenControl(),
                new ol.control.ScaleLine()
            ]),
            view: new ol.View({
                center: ol.proj.fromLonLat([25.3, 42.7]),
                zoom: 7
            })
        });

        setBaseMap(options.baseMap || 'osm');
        initPopup();

        // Some types appear only when zoomed in, so the legend depends on the zoom level.
        olMap.on('moveend', notifyChange);
    }

    function setBaseMap(id) {
        let visible = baseLayers.byId[id] || baseLayers.byId.osm;

        baseLayers.all.forEach(layer => layer.setVisible(visible.indexOf(layer) !== -1));
    }

    // ------------------------------------------------------------------ projection detection

    const MAP_PROJECTION = 'EPSG:3857';

    // Codes that mean the same projection as one OpenLayers already knows.
    const CRS_ALIASES = {
        'CRS84': 'EPSG:4326',
        'EPSG:900913': 'EPSG:3857',
        'EPSG:102100': 'EPSG:3857',
        'EPSG:102113': 'EPSG:3857'
    };

    // Coordinate systems used for data in Bulgaria, reprojected with proj4js.
    // Definitions from the EPSG registry (epsg.io / spatialreference.org).
    const PROJ4_DEFS = {
        'EPSG:7801': ['BGS2005 / CCS2005', '+proj=lcc +lat_0=42.6678756833333 +lon_0=25.5 +lat_1=42 +lat_2=43.3333333333333 +x_0=500000 +y_0=4725824.3591 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs'],
        'EPSG:7803': ['BGS2005 / UTM 34N', '+proj=utm +zone=34 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs'],
        // The EPSG registry pairs this CRS with the "UTM zone 34N" conversion, contradicting its name
        // and its area of use (east of 24°E = zone 35). Zone 35 is used here.
        'EPSG:7804': ['BGS2005 / UTM 35N', '+proj=utm +zone=35 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs'],
        'EPSG:7805': ['BGS2005 / UTM 36N', '+proj=utm +zone=36 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs'],
        'EPSG:32634': ['WGS84 / UTM 34N', '+proj=utm +zone=34 +datum=WGS84 +units=m +no_defs'],
        'EPSG:32635': ['WGS84 / UTM 35N', '+proj=utm +zone=35 +datum=WGS84 +units=m +no_defs'],
        'EPSG:25834': ['ETRS89 / UTM 34N', '+proj=utm +zone=34 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs'],
        'EPSG:25835': ['ETRS89 / UTM 35N', '+proj=utm +zone=35 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs'],
        'EPSG:4258': ['ETRS89', '+proj=longlat +ellps=GRS80 +no_defs'],
        'EPSG:3035': ['ETRS89 / LAEA Europe', '+proj=laea +lat_0=52 +lon_0=10 +x_0=4321000 +y_0=3210000 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs']
    };

    const PROJECTION_NAMES = {
        'EPSG:4326': 'WGS84',
        'EPSG:3857': 'Web Mercator'
    };

    if (window.proj4 && ol.proj.proj4) {
        Object.keys(PROJ4_DEFS).forEach(function (code) {
            proj4.defs(code, PROJ4_DEFS[code][1]);
            PROJECTION_NAMES[code] = PROJ4_DEFS[code][0];
        });

        ol.proj.proj4.register(proj4);
    }

    function projectionLabel(code) {
        return (PROJECTION_NAMES[code] ? PROJECTION_NAMES[code] + ' ' : '') + '(' + code + ')';
    }

    // "urn:ogc:def:crs:EPSG::7801", "EPSG:7801", "urn:ogc:def:crs:OGC:1.3:CRS84" -> a code
    // OpenLayers can reproject from, or null.
    function crsFromName(name) {
        let text = String(name).trim();
        let match = /(?:EPSG:+|^)(\d+)$/.exec(text);
        let code = match ? 'EPSG:' + match[1] : (/CRS84$/i.test(text) ? 'CRS84' : null);

        if (!code) {
            return null;
        }

        code = CRS_ALIASES[code] || code;

        return ol.proj.get(code) ? code : null;
    }

    // Visits up to `limit` coordinate pairs of any geometry.
    function sampleCoordinates(geojson, limit) {
        let samples = [];

        function walk(coords) {
            if (samples.length >= limit || !Array.isArray(coords)) {
                return;
            }

            if (typeof coords[0] === 'number') {
                samples.push(coords);

                return;
            }

            for (let i = 0; i < coords.length && samples.length < limit; i++) {
                walk(coords[i]);
            }
        }

        function visitGeometry(geometry) {
            if (!geometry) {
                return;
            }

            if (geometry.type === 'GeometryCollection') {
                (geometry.geometries || []).forEach(visitGeometry);
            } else {
                walk(geometry.coordinates);
            }
        }

        if (geojson.type === 'FeatureCollection') {
            (geojson.features || []).forEach(f => samples.length < limit && visitGeometry(f && f.geometry));
        } else if (geojson.type === 'Feature') {
            visitGeometry(geojson.geometry);
        } else {
            visitGeometry(geojson);
        }

        return samples;
    }

    // Returns the projection the file's coordinates are in: the declared "crs" if it is one we
    // know, otherwise WGS84 when every sampled coordinate fits in degrees, otherwise Web Mercator.
    function detectProjection(geojson) {
        let declared = geojson && geojson.crs && geojson.crs.properties && geojson.crs.properties.name;

        if (declared) {
            let known = crsFromName(declared);

            if (known) {
                return known;
            }
        }

        let samples = sampleCoordinates(geojson, 2000);

        if (samples.length === 0) {
            return MAP_PROJECTION;
        }

        let degrees = samples.every(c => Math.abs(c[0]) <= 180 && Math.abs(c[1]) <= 90);

        return degrees ? 'EPSG:4326' : MAP_PROJECTION;
    }

    // Name of a declared "crs" we cannot reproject, or null.
    function unsupportedCrs(geojson) {
        let declared = geojson && geojson.crs && geojson.crs.properties && geojson.crs.properties.name;

        return declared && !crsFromName(declared) ? String(declared) : null;
    }

    function readGeoJSON(geojson) {
        return (new ol.format.GeoJSON()).readFeatures(geojson, {
            dataProjection: detectProjection(geojson),
            featureProjection: MAP_PROJECTION
        });
    }

    // ------------------------------------------------------------------ data layers

    function addLayer(id, title, geojson) {
        if (dataLayers[id]) {
            return dataLayers[id];
        }

        let features = readGeoJSON(geojson);

        let layer = new ol.layer.Vector({
            source: new ol.source.Vector({ features: features }),
            style: styleFunction
        });

        layer.set('title', title);
        layer.on('change:visible', notifyChange);

        dataLayers[id] = layer;
        olMap.addLayer(layer);

        notifyChange();

        return layer;
    }

    // ------------------------------------------------------------------ WMS / WFS styles

    // The style settings of a service are checked on the server (server/ows.py, STYLE_FIELDS);
    // colours are always #rrggbb, so they can go into SVG markup as they are.
    const SERVICE_STYLE_DEFAULTS = {
        strokeColor: '#ffcc00', strokeWidth: 1.5, strokeDash: 'solid', fillColor: '#ffcc00', fillOpacity: 0.15,
        pointRadius: 5, label: '', labelColor: '#ffffff', labelSize: 12, labelBold: false, labelHalo: true,
        labelHaloColor: '#000000', labelMinZoom: 16, declutter: true, opacity: 1
    };

    const DASH_PATTERNS = { solid: undefined, dash: [8, 6], dot: [1, 4] };

    function rgba(hex, alpha) {
        let n = parseInt(hex.slice(1), 16);

        return 'rgba(' + (n >> 16) + ', ' + ((n >> 8) & 255) + ', ' + (n & 255) + ', ' + alpha + ')';
    }

    // Resolution of the map (Web Mercator) at a zoom level.
    function resolutionAtZoom(zoom) {
        return 2 * Math.PI * 6378137 / 256 / Math.pow(2, zoom);
    }

    function serviceStyleFunction(settings) {
        let style = Object.assign({}, SERVICE_STYLE_DEFAULTS, settings);
        let lineDash = DASH_PATTERNS[style.strokeDash];
        let strokeStyle = style.strokeWidth > 0 ? stroke(style.strokeColor, style.strokeWidth, lineDash) : undefined;
        let fillStyle = style.fillOpacity > 0 ? fill(rgba(style.fillColor, style.fillOpacity)) : undefined;
        let image = new ol.style.Circle({
            radius: style.pointRadius,
            stroke: strokeStyle || stroke(style.strokeColor, 1),
            fill: fillStyle
        });
        let base = new ol.style.Style({ stroke: strokeStyle, fill: fillStyle, image: image });

        if (!style.label) {
            return () => base;
        }

        let weight = style.labelBold ? 'bold' : 'normal';
        let halo = style.labelHalo ? style.labelHaloColor : null;
        let maxResolution = resolutionAtZoom(style.labelMinZoom) * 1.01;

        // One style per kind of geometry, its text set for each feature as it is drawn.
        function labelled(text) {
            text.setOverflow(true);

            return new ol.style.Style({ stroke: strokeStyle, fill: fillStyle, image: image, text: text });
        }

        let styles = {
            point: labelled(label('', style.labelColor, halo, style.labelSize, weight, 0, -(style.pointRadius + style.labelSize / 2 + 3))),
            line: labelled(label('', style.labelColor, halo, style.labelSize, weight)),
            area: labelled(label('', style.labelColor, halo, style.labelSize, weight))
        };
        styles.line.getText().setPlacement('line');

        return function (feature, resolution) {
            let value = feature.get(style.label);

            if (resolution > maxResolution || value === undefined || value === null || value === '' || typeof value === 'object') {
                return base;
            }

            let type = feature.getGeometry() ? feature.getGeometry().getType() : '';
            let labelStyle = /Point/.test(type) ? styles.point : /LineString/.test(type) ? styles.line : styles.area;

            labelStyle.getText().setText(String(value));

            return labelStyle;
        };
    }

    // Legend swatch of a WFS layer for the geometry it has most of.
    function serviceSwatch(settings, shape) {
        let style = Object.assign({}, SERVICE_STYLE_DEFAULTS, settings);
        let dash = { dash: '4 3', dot: '1 2' }[style.strokeDash];

        return swatchSvg({
            shape: shape, stroke: style.strokeColor, width: Math.min(style.strokeWidth, 3) || 0.5, dash: dash,
            fill: rgba(style.fillColor, style.fillOpacity), radius: Math.min(style.pointRadius, 6)
        });
    }

    // Larger sample for the style dialog: an area, a line and a point, with a label.
    function servicePreviewSvg(settings, sampleText) {
        let style = Object.assign({}, SERVICE_STYLE_DEFAULTS, settings);
        let dash = { dash: ' stroke-dasharray="8 6"', dot: ' stroke-dasharray="1 4" stroke-linecap="round"' }[style.strokeDash] || '';
        let strokeAttrs = ' stroke="' + style.strokeColor + '" stroke-width="' + style.strokeWidth + '"' + dash;
        let fillColor = rgba(style.fillColor, style.fillOpacity);
        let text = '';

        if (style.label) {
            let halo = style.labelHalo ? ' stroke="' + style.labelHaloColor + '" stroke-width="3" paint-order="stroke"' : '';

            text = '<text x="60" y="50" text-anchor="middle" dominant-baseline="middle" font-family=\'' + FONT + '\' font-size="' + style.labelSize +
                '" font-weight="' + (style.labelBold ? 'bold' : 'normal') + '" fill="' + style.labelColor + '"' + halo + '>' +
                escapeHtml(sampleText) + '</text>';
        }

        return '<svg width="100%" height="100" viewBox="0 0 260 100" role="img" opacity="' + style.opacity + '">' +
            '<polygon points="12,18 104,10 112,84 20,90"' + strokeAttrs + ' fill="' + fillColor + '"/>' + text +
            '<polyline points="134,82 166,30 196,66 226,18" fill="none"' + strokeAttrs + '/>' +
            '<circle cx="244" cy="74" r="' + style.pointRadius + '"' + strokeAttrs.replace(dash, '') + ' fill="' + fillColor + '"/>' +
            '</svg>';
    }

    // ------------------------------------------------------------------ WMS / WFS services

    // WFS 2.0 services name ETRS89 by URN in GML, with latitude first. ETRS89 and WGS84 differ by
    // well under a metre, so it is treated as WGS84; only the axis order matters for reading.
    // Registered by its full name: otherwise OpenLayers maps the URN to the proj4 "EPSG:4258",
    // which has longitude first.
    ['urn:ogc:def:crs:EPSG::4258', 'http://www.opengis.net/def/crs/EPSG/0/4258'].forEach(function (code) {
        let projection = new ol.proj.Projection({ code: code, units: 'degrees', axisOrientation: 'neu', extent: [-180, -90, 180, 90], global: true });

        ol.proj.addProjection(projection);
        ol.proj.addEquivalentProjections([ol.proj.get('EPSG:4326'), projection]);
        ol.proj.addCoordinateTransforms(projection, MAP_PROJECTION, c => ol.proj.fromLonLat(c), c => ol.proj.toLonLat(c));
    });

    const WEB_MERCATOR_CODES = ['EPSG:3857', 'EPSG:900913', 'EPSG:102100', 'EPSG:102113'];
    const GEOGRAPHIC_CODES = ['EPSG:4326', 'CRS:84', 'EPSG:4258'];

    // The coordinate system to request a service layer in, from those it offers: Web Mercator
    // (no reprojection), then WGS84, then a projected system defined above; null if none fits.
    // WMS images in ETRS89 are not used: OpenLayers would send their bounds in the wrong axis order.
    function serviceCrs(kind, offered) {
        let preferred = WEB_MERCATOR_CODES.concat(kind === 'wfs' ? GEOGRAPHIC_CODES : GEOGRAPHIC_CODES.slice(0, 2));
        let found = preferred.find(code => offered.indexOf(code) !== -1);

        return found || offered.find(code => PROJ4_DEFS[code] && ol.proj.get(code).getUnits() === 'm') || null;
    }

    // service: { id, kind, title, layer, version, crs, format }
    // options.mapUrl: WMS image address; options.loadFeatures(bbox) -> Promise of { format, text, limit };
    // options.onError(error), options.onLimit(count): called on failures and on truncated WFS results.
    function addServiceLayer(id, service, options) {
        if (dataLayers[id]) {
            return dataLayers[id];
        }

        let layer = service.kind === 'wms' ? wmsLayer(service, options) : wfsLayer(service, options);

        layer.set('title', service.title);
        layer.setOpacity(service.style && typeof service.style.opacity === 'number' ? service.style.opacity : 1);
        layer.on('change:visible', notifyChange);

        dataLayers[id] = layer;
        olMap.addLayer(layer);

        notifyChange();

        return layer;
    }

    function wmsLayer(service, options) {
        return new ol.layer.Image({
            source: new ol.source.ImageWMS({
                url: options.mapUrl,
                params: { LAYERS: service.layer, VERSION: service.version, FORMAT: service.format, STYLES: '' },
                projection: GEOGRAPHIC_CODES.indexOf(service.crs) !== -1 ? service.crs : ol.proj.get(service.crs) ? service.crs : MAP_PROJECTION,
                ratio: 1,
                // Loaded with fetch to read the server's error message when the service fails.
                imageLoadFunction: function (image, src) {
                    let img = image.getImage();

                    api.fetchRaw(src).then(response => response.blob()).then(function (blob) {
                        let objectUrl = URL.createObjectURL(blob);

                        img.addEventListener('load', () => URL.revokeObjectURL(objectUrl), { once: true });
                        img.addEventListener('error', () => URL.revokeObjectURL(objectUrl), { once: true });
                        img.src = objectUrl;
                    }, function (error) {
                        img.src = 'data:,';   // marks the image as failed
                        options.onError(error);
                    });
                }
            })
        });
    }

    function wfsLayer(service, options) {
        let geographic = GEOGRAPHIC_CODES.indexOf(service.crs) !== -1;
        let dataProjection = geographic ? 'EPSG:4326' : service.crs;
        let version = ['1.0.0', '1.1.0', '2.0.0'].indexOf(service.version) !== -1 ? service.version : undefined;
        let source;

        source = new ol.source.Vector({
            strategy: ol.loadingstrategy.bbox,
            loader: function (extent, resolution, projection, success, failure) {
                let bbox = ol.proj.transformExtent(extent, projection, dataProjection);

                if (geographic) {
                    bbox = [Math.max(bbox[0], -180), Math.max(bbox[1], -90), Math.min(bbox[2], 180), Math.min(bbox[3], 90)];
                }

                options.loadFeatures(bbox).then(function (result) {
                    let readOptions = { dataProjection: dataProjection, featureProjection: projection };
                    let features, matched;

                    // numberMatched (WFS 2.0) or totalFeatures (GeoServer): how many the area has. Services
                    // may return fewer than asked for, so this tells whether the result is complete.
                    if (result.format === 'json') {
                        let doc = JSON.parse(result.text);

                        matched = doc.numberMatched !== undefined ? doc.numberMatched : doc.totalFeatures;
                        features = new ol.format.GeoJSON().readFeatures(doc, readOptions);
                    } else {
                        let match = /\bnumberMatched="(\d+)"/.exec(result.text.slice(0, 10000));

                        matched = match ? Number(match[1]) : undefined;
                        features = new ol.format.WFS({ version: version }).readFeatures(result.text, readOptions);
                    }

                    source.addFeatures(features);
                    success(features);

                    // Not all features of the area: load it again after the next move, which, zoomed in,
                    // gets the ones left out.
                    if (features.length >= result.limit || (typeof matched === 'number' && matched > features.length)) {
                        source.removeLoadedExtent(extent);
                        options.onLimit(features.length);
                    }

                    notifyChange();
                }).catch(function (error) {
                    source.removeLoadedExtent(extent);
                    failure();
                    options.onError(error);
                });
            }
        });

        let layer = new ol.layer.Vector({
            source: source,
            style: serviceStyleFunction(service.style),
            declutter: Boolean(service.style && service.style.declutter)
        });

        // The legend shows the layer under its own name and style, not by geometry type.
        layer.set('serviceStyle', service.style || {});

        return layer;
    }

    function setLayerVisible(id, visible) {
        if (dataLayers[id]) {
            dataLayers[id].setVisible(visible);
        }
    }

    function getFeatureCount(id) {
        return dataLayers[id] instanceof ol.layer.Vector ? dataLayers[id].getSource().getFeatures().length : 0;
    }

    function zoomToLayers(ids) {
        let extent = ol.extent.createEmpty();

        ids.forEach(function (id) {
            if (dataLayers[id] instanceof ol.layer.Vector && dataLayers[id].getSource().getFeatures().length > 0) {
                ol.extent.extend(extent, dataLayers[id].getSource().getExtent());
            }
        });

        if (ol.extent.isEmpty(extent)) {
            return false;
        }

        olMap.getView().fit(extent, { padding: [40, 40, 40, 40], maxZoom: maxZoomFor(extent), duration: 400 });

        return true;
    }

    // A single point has an empty extent; don't zoom all the way in on it.
    function maxZoomFor(extent) {
        return ol.extent.getWidth(extent) === 0 && ol.extent.getHeight(extent) === 0 ? 15 : 18;
    }

    function onChange(listener) {
        changeListeners.push(listener);
    }

    function notifyChange() {
        changeListeners.forEach(listener => listener());
    }

    // ------------------------------------------------------------------ legend

    // Entries for the feature types present in the visible data layers.
    function getLegend() {
        return legendFor(Object.keys(dataLayers).map(id => dataLayers[id]), olMap.getView().getResolution());
    }

    // hidden: the type is not drawn at this resolution (zoom in to see it).
    function legendFor(layers, resolution) {
        let counts = {};

        let services = [];

        layers.forEach(function (layer) {
            if (!layer.getVisible() || !(layer instanceof ol.layer.Vector)) {
                return;
            }

            if (layer.get('serviceStyle')) {
                let features = layer.getSource().getFeatures();
                let shapes = { point: 0, line: 0, polygon: 0 };

                features.forEach(function (feature) {
                    let type = feature.getGeometry() ? feature.getGeometry().getType() : '';
                    shapes[/Point/.test(type) ? 'point' : /LineString/.test(type) ? 'line' : 'polygon']++;
                });

                let shape = Object.keys(shapes).reduce((a, b) => shapes[b] > shapes[a] ? b : a, 'polygon');

                services.push({
                    key: 'service:' + layer.get('title'),
                    label: layer.get('title'),
                    count: features.length,
                    swatch: serviceSwatch(layer.get('serviceStyle'), shape),
                    hidden: false
                });

                return;
            }

            layer.getSource().getFeatures().forEach(function (feature) {
                let key = featureKey(feature);
                counts[key] = (counts[key] || 0) + 1;
            });
        });

        return Object.keys(counts).map(function (key) {
            let def = STYLE_DEFS[key] || STYLE_DEFS['GeometryCollection:default'];

            return {
                key: key,
                label: i18n.t(def.label),
                count: counts[key],
                swatch: swatchSvg(def.swatch),
                hidden: hiddenAt(def, resolution)
            };
        }).concat(services);
    }

    function swatchSvg(s) {
        let dash = s.dash ? ' stroke-dasharray="' + s.dash + '"' : '';
        let width = s.width || 1;
        let body;

        switch (s.shape) {
            case 'point':
                body = '<circle cx="12" cy="8" r="' + (s.radius || 5) + '" stroke="' + s.stroke + '" stroke-width="' + width + '" fill="' + (s.fill || 'none') + '"/>';
                break;
            case 'line':
                body = '<line x1="2" y1="8" x2="22" y2="8" stroke="' + s.stroke + '" stroke-width="' + width + '"' + dash + '/>';
                break;
            case 'polygon':
                body = '<rect x="3" y="2" width="18" height="12" stroke="' + s.stroke + '" stroke-width="' + width + '" fill="' + s.fill + '"' + dash + '/>';
                break;
            default:
                body = '<text x="12" y="13" text-anchor="middle" font-size="13" font-family="sans-serif" fill="' + s.fill + '">Aa</text>';
        }

        return '<svg width="24" height="16" viewBox="0 0 24 16" aria-hidden="true">' + body + '</svg>';
    }

    // ------------------------------------------------------------------ popup

    const PROPERTY_LABELS = {
        name: 'Име',
        type: 'Тип',
        intersection_number: 'Номер',
        railroad_station: 'Гара',
        text: 'Текст',
        identifier: 'Идентификатор',
        area: 'Площ (м²)',
        date: 'Дата',
        cad_type: 'Тип на контура',
        cad_layer: 'Слой'
    };

    function escapeHtml(value) {
        return String(value).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }

    function initPopup() {
        let container = document.getElementById('popup');
        let content = document.getElementById('popup-content');
        let closer = document.getElementById('popup-closer');

        if (!container) {
            return;
        }

        overlay = new ol.Overlay({
            element: container,
            autoPan: true,
            autoPan: { animation: { duration: 250 } },
            offset: [0, -10]
        });

        olMap.addOverlay(overlay);

        closer.onclick = function () {
            overlay.setPosition(undefined);
            closer.blur();

            return false;
        };

        olMap.on('singleclick', function (e) {
            let hit = olMap.forEachFeatureAtPixel(e.pixel, (feature, layer) => ({ feature: feature, layer: layer }),
                { layerFilter: layer => layer instanceof ol.layer.Vector, hitTolerance: 4 });

            if (!hit) {
                overlay.setPosition(undefined);

                return;
            }

            content.innerHTML = popupHtml(hit.feature, hit.layer);
            overlay.setPosition(e.coordinate);
        });

        olMap.on('pointermove', function (e) {
            if (e.dragging) {
                return;
            }

            let hit = olMap.hasFeatureAtPixel(e.pixel, { layerFilter: layer => layer instanceof ol.layer.Vector, hitTolerance: 4 });

            olMap.getTargetElement().style.cursor = hit ? 'pointer' : '';
        });
    }

    function popupHtml(feature, layer) {
        let serviceStyle = layer.get('serviceStyle');
        let def = serviceStyle ? null : STYLE_DEFS[featureKey(feature)];
        let props = feature.getProperties();
        let label = def ? i18n.t(def.label) : null;
        // WFS features: the attribute chosen as their label (e.g. the parcel number) names them.
        let labelValue = serviceStyle && serviceStyle.label ? props[serviceStyle.label] : undefined;
        let title = (labelValue !== undefined && labelValue !== null && labelValue !== '' && typeof labelValue !== 'object' ? labelValue : null) ||
            props.name || label || i18n.t('Обект');
        let rows = '';

        Object.keys(props).forEach(function (key) {
            let value = props[key];

            if (key === feature.getGeometryName() || key === 'name' || value === null || value === undefined || typeof value === 'object') {
                return;
            }

            if (key === 'type' && def) {
                value = /^(cad|gpx)-/.test(value) ? label : label + ' (' + value + ')';
            }

            rows += '<tr><th>' + escapeHtml(PROPERTY_LABELS[key] ? i18n.t(PROPERTY_LABELS[key]) : key) + '</th><td>' + escapeHtml(value) + '</td></tr>';
        });

        return '<div class="ol-popup-title">' + escapeHtml(title) + '</div>' +
            '<div class="ol-popup-layer">' + escapeHtml(layer.get('title') || '') + '</div>' +
            (rows ? '<table class="ol-popup-props">' + rows + '</table>' : '');
    }

    // ------------------------------------------------------------------ single-file preview

    // Small standalone map showing one GeoJSON document with the regular styles.
    function createPreview(target, geojson) {
        let features = readGeoJSON(geojson);
        let source = new ol.source.Vector({ features: features });
        let layer = new ol.layer.Vector({ source: source, style: styleFunction });

        let preview = new ol.Map({
            target: target,
            layers: [new ol.layer.Tile({ source: new ol.source.OSM() }), layer],
            controls: defaultControls().extend([
                fullScreenControl(),
                new ol.control.ScaleLine()
            ]),
            view: new ol.View({ center: ol.proj.fromLonLat([25.3, 42.7]), zoom: 7 })
        });

        function fit(extent) {
            if (!ol.extent.isEmpty(extent)) {
                preview.getView().fit(extent, { size: preview.getSize(), padding: [30, 30, 30, 30], maxZoom: maxZoomFor(extent), duration: 300 });
            }
        }

        if (features.length > 0) {
            preview.getView().fit(source.getExtent(), { size: preview.getSize(), padding: [30, 30, 30, 30], maxZoom: maxZoomFor(source.getExtent()) });
        }

        return {
            features: features,
            getLegend: () => legendFor([layer], preview.getView().getResolution()),
            onChange: listener => preview.on('moveend', listener),
            zoomToFeature: function (feature) {
                if (feature.getGeometry()) {
                    fit(feature.getGeometry().getExtent());
                }
            },
            zoomToAll: function () {
                fit(source.getExtent());
            }
        };
    }

    function updateSize() {
        if (olMap) {
            olMap.updateSize();
        }
    }

    return {
        BASE_MAPS: BASE_MAPS,
        init: init,
        setBaseMap: setBaseMap,
        addLayer: addLayer,
        addServiceLayer: addServiceLayer,
        serviceCrs: serviceCrs,
        servicePreviewSvg: servicePreviewSvg,
        SERVICE_STYLE_DEFAULTS: SERVICE_STYLE_DEFAULTS,
        setLayerVisible: setLayerVisible,
        getFeatureCount: getFeatureCount,
        zoomToLayers: zoomToLayers,
        getLegend: getLegend,
        onChange: onChange,
        updateSize: updateSize,
        createPreview: createPreview,
        typeLabel: feature => STYLE_DEFS[featureKey(feature)] ? i18n.t(STYLE_DEFS[featureKey(feature)].label) : undefined,
        detectProjection: detectProjection,
        projectionLabel: projectionLabel,
        unsupportedCrs: unsupportedCrs
    };
}());
