import hashlib

from django.core.cache import cache
from django.http import Http404
from django.utils.cache import get_conditional_response
from rest_framework import status
from rest_framework.response import Response

from kolibri.core.api import ReadOnlyValuesViewset
from kolibri.core.content.utils.cache import REMOTE_URL_PARAM
from kolibri.core.discovery.utils.network.client import NetworkClient
from kolibri.core.discovery.utils.network.errors import NetworkLocationNotFound
from kolibri.core.discovery.utils.network.errors import NetworkLocationResponseFailure
from kolibri.core.discovery.utils.network.errors import ResourceGoneError
from kolibri.utils.conf import OPTIONS


class RemoteMixin:
    def _should_proxy_request(self, request):
        return REMOTE_URL_PARAM in request.GET

    def _get_request_headers(self, request):
        return {
            "Accept": request.META.get("HTTP_ACCEPT"),
            # Don't proxy client's accept encoding headers as it may include br for brotli
            # that we cannot rely on having decompression for available on the server.
            "Accept-Language": request.META.get("HTTP_ACCEPT_LANGUAGE"),
            "Content-Type": request.META.get("CONTENT_TYPE"),
        }

    def _get_response_headers(self, response):
        headers = {}
        header_names = ["Etag", "Date", "Last-Modified"]
        for header_name in header_names:
            if header_name in response.headers:
                headers[header_name] = response.headers[header_name]
        return headers

    def update_data(self, response_data, baseurl):
        return response_data

    def update_request_params(self, params, device_info):
        # Hook for subclasses that proxy to a remote peer: rewrite query params
        # so a request keeps working regardless of the Kolibri version exposing
        # the endpoint being proxied to (e.g. remapping renamed params).
        # Default is a no-op; device_info describes the peer being queried.
        return params

    def _hande_proxied_request(self, request):
        full_path = request.get_full_path().split("?")[0]
        remote_path = full_path.replace(
            "/{}api/content/".format(
                OPTIONS["Deployment"]["URL_PATH_PREFIX"].lstrip("/")
            ),
            "/api/public/v2/",
        )
        baseurl = request.GET[REMOTE_URL_PARAM]
        qs = request.GET.copy()
        del qs[REMOTE_URL_PARAM]
        try:
            client = NetworkClient.build_for_address(baseurl)
        except NetworkLocationNotFound as e:
            raise Http404("Remote resource not found") from e
        qs = self.update_request_params(qs, client.device_info)
        url_key = hashlib.md5(request.build_absolute_uri().encode()).hexdigest()
        cache_key = f"remote_metadata_data:{url_key}"
        cached = cache.get(cache_key)
        request_headers = self._get_request_headers(request)
        if cached is not None:
            request_headers["If-None-Match"] = cached[1]["Etag"]
        try:
            response = client.get(remote_path, params=qs, headers=request_headers)
        except NetworkLocationResponseFailure as e:
            cache.delete(cache_key)
            if e.response.status_code == status.HTTP_404_NOT_FOUND:
                raise Http404("Remote resource not found") from e
            raise ResourceGoneError from e

        status_code = response.status_code
        if status_code == status.HTTP_304_NOT_MODIFIED and cached is not None:
            content, headers = cached
            status_code = status.HTTP_200_OK
        else:
            headers = self._get_response_headers(response)
            content = None
            if status_code != status.HTTP_304_NOT_MODIFIED:
                try:
                    content = self.update_data(response.json(), baseurl)
                except ValueError:
                    content = response.content
            if status_code == status.HTTP_200_OK and "Etag" in headers:
                cache.set(cache_key, (content, headers), timeout=3600)
            else:
                cache.delete(cache_key)

        return get_conditional_response(
            request,
            etag=headers.get("Etag"),
            response=Response(content, status=status_code, headers=headers),
        )


class RemoteViewSet(ReadOnlyValuesViewset, RemoteMixin):
    def retrieve(self, request, pk=None):
        if pk is None:
            raise Http404
        if self._should_proxy_request(request):
            return self._hande_proxied_request(request)
        return super().retrieve(request, pk=pk)

    def list(self, request, *args, **kwargs):
        if self._should_proxy_request(request):
            return self._hande_proxied_request(request)
        return super().list(request, *args, **kwargs)
