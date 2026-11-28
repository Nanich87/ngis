'use strict';

let projectService = (function () {

    function url(...parts) {
        return '/api/projects' + parts.map(p => '/' + encodeURIComponent(p)).join('');
    }

    function createProject(name, year) {
        return api.post(url(), { name: name, year: year });
    }

    // Also deletes all of the project's files (ON DELETE CASCADE).
    function renameProject(id, name) {
        return api.patch(url(id), { name: name });
    }

    function deleteProject(id) {
        return api.delete(url(id));
    }

    function getProjects() {
        return api.get(url());
    }

    // { id, name, year, data: { fileId: title } }
    function getProjectById(id) {
        return api.get(url(id));
    }

    // [{ id, title, content }]
    function getProjectData(id) {
        return api.get(url(id, 'layers'));
    }

    function getProjectDataByFileId(pid, fid) {
        return api.get(url(pid, 'layers', fid));
    }

    function removeProjectDataByFileId(pid, fid) {
        return api.delete(url(pid, 'layers', fid));
    }

    function addProjectData(id, title, content) {
        return api.post(url(id, 'layers'), { title: title, content: content });
    }

    // data: the CAD file as base64; the server converts it to GeoJSON.
    function addCadFile(id, title, data) {
        return api.post(url(id, 'layers', 'cad'), { title: title, data: data });
    }

    // data: the GPX file as base64; the server converts it to GeoJSON.
    function addGpxFile(id, title, data) {
        return api.post(url(id, 'layers', 'gpx'), { title: title, data: data });
    }

    // ------------------------------------------------------------------ WMS / WFS services

    // { title, version, format, layers: [{ name, title, crs: [...] }] }
    function getServiceCapabilities(kind, address) {
        return api.post('/api/services/capabilities', { kind: kind, url: address });
    }

    // [{ id, kind, title, url, layer, version, crs, format }]
    function getServices(id) {
        return api.get(url(id, 'services'));
    }

    function addService(id, service) {
        return api.post(url(id, 'services'), service);
    }

    // Name and style.
    function updateService(pid, sid, changes) {
        return api.patch(url(pid, 'services', sid), changes);
    }

    // { attributes: [name, ...] } of a WFS layer, for its labels.
    function getServiceAttributes(address, layer, version) {
        return api.post('/api/services/attributes', { url: address, layer: layer, version: version });
    }

    function removeService(pid, sid) {
        return api.delete(url(pid, 'services', sid));
    }

    // WMS images go through the server, which adds the stored layer to BBOX, WIDTH and HEIGHT.
    function serviceMapUrl(pid, sid) {
        return url(pid, 'services', sid, 'map');
    }

    // WFS features in bbox (in the service's CRS) -> { format: 'json' | 'xml', text, limit }
    function getServiceFeatures(pid, sid, bbox) {
        return api.fetchRaw(url(pid, 'services', sid, 'features') + '?bbox=' + bbox.join(',')).then(function (response) {
            return response.text().then(text => ({
                format: response.headers.get('X-Ngis-Format'),
                limit: Number(response.headers.get('X-Ngis-Limit')) || Infinity,
                text: text
            }));
        });
    }

    return {
        getServiceCapabilities: getServiceCapabilities,
        getServices: getServices,
        addService: addService,
        updateService: updateService,
        getServiceAttributes: getServiceAttributes,
        removeService: removeService,
        serviceMapUrl: serviceMapUrl,
        getServiceFeatures: getServiceFeatures,
        addCadFile: addCadFile,
        addGpxFile: addGpxFile,
        createProject: createProject,
        deleteProject: deleteProject,
        renameProject: renameProject,
        getProjects: getProjects,
        getProjectById: getProjectById,
        getProjectData: getProjectData,
        addProjectData: addProjectData,
        getProjectDataByFileId: getProjectDataByFileId,
        removeProjectDataByFileId: removeProjectDataByFileId
    };
}());
