'use strict';

// Thin JSON client for the nGIS backend (replaces the Firebase SDK).
let api = (function () {

    // Error with the server's message from a failed response.
    function responseError(response) {
        return response.json().catch(() => ({})).then(function (body) {
            let error = new Error(body.error || ('HTTP ' + response.status));
            error.status = response.status;
            error.field = body.field;   // request field the error is about, if any

            throw error;
        });
    }

    // Non-JSON responses (WMS images, WFS features); errors still come as JSON.
    function fetchRaw(url) {
        return fetch(url, { credentials: 'same-origin', headers: { 'Accept-Language': i18n.lang } }).then(function (response) {
            return response.ok ? response : responseError(response);
        });
    }

    function request(method, url, data) {
        let options = {
            method: method,
            credentials: 'same-origin',
            // Server messages come back in the interface language.
            headers: { 'Accept': 'application/json', 'Accept-Language': i18n.lang }
        };

        if (data !== undefined) {
            options.headers['Content-Type'] = 'application/json';
            options.body = JSON.stringify(data);
        }

        return fetch(url, options).then(function (response) {
            if (!response.ok) {
                return responseError(response);
            }

            return response.json().catch(() => ({}));
        });
    }

    return {
        get: url => request('GET', url),
        post: (url, data) => request('POST', url, data === undefined ? {} : data),
        patch: (url, data) => request('PATCH', url, data),
        delete: url => request('DELETE', url),
        fetchRaw: fetchRaw
    };
}());
