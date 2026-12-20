# -----------------------------------------------------------------------------
# Predbat Home Battery System
# Copyright Trefor Southwell 2026 - All Rights Reserved
# This application maybe used for personal use only and not for commercial use
# -----------------------------------------------------------------------------

"""Tests for plugin page registration, routing, navigation and rendering."""

import asyncio

from aiohttp import web as aiohttp_web
from aiohttp.test_utils import make_mocked_request

from web import PLUGIN_API_HELPER, WebInterface
from web_helper import get_menu_html


def make_web():
    """Build the small part of WebInterface needed by registration tests."""
    web = WebInterface.__new__(WebInterface)
    web.registered_endpoints = []
    web.registered_pages = {}
    web.log = lambda message: None
    return web


def plugin_request(query):
    """Build a GET request for the classic plugin page route."""
    return make_mocked_request("GET", "/plugin" + query)


def test_register_plugin_page_stores_fragment_handler_by_id():
    """A registered page is stored by its id; plugin endpoints stay separate from the page."""
    web = make_web()

    async def page_handler(request):
        return "<h1>Plugin content</h1>"

    web.register_page("example_page", "Example Plugin Page", "view-dashboard", handler=page_handler)
    web.register_endpoint("/api/example_page", page_handler, "GET")

    assert [endpoint["path"] for endpoint in web.registered_endpoints] == ["/api/example_page"]
    assert web.registered_pages["example_page"] == {
        "id": "example_page",
        "title": "Example Plugin Page",
        "icon": "view-dashboard",
        "handler": page_handler,
    }


def test_register_plugin_page_rejects_duplicate_ids():
    """Two plugin pages cannot share an id, since the id is what selects the page."""
    web = make_web()

    async def page_handler(request):
        return "<p>content</p>"

    web.register_page("first", "First", handler=page_handler)
    try:
        web.register_page("first", "Second", handler=page_handler)
    except ValueError as err:
        assert "unique" in str(err)
    else:
        raise AssertionError("A duplicate plugin page id should be rejected")


def test_register_plugin_page_requires_async_handler():
    """Synchronous or missing handlers would block or break the web event loop."""
    web = make_web()

    async def async_handler(request):
        return "<p>content</p>"

    def sync_handler(request):
        return "<p>content</p>"

    try:
        web.register_page("missing", "Missing")
    except ValueError as err:
        assert "asynchronous" in str(err)
    else:
        raise AssertionError("A missing handler should be rejected")

    try:
        web.register_page("sync", "Synchronous", handler=sync_handler)
    except ValueError as err:
        assert "asynchronous" in str(err)
    else:
        raise AssertionError("A synchronous handler should be rejected")

    web.register_page("async", "Asynchronous", handler=async_handler)


def test_register_plugin_page_validates_page_ids_and_icons():
    """Page ids go into URLs and icons into class names, so both are restricted to safe characters."""
    web = make_web()

    async def page_handler(request):
        return "<p>content</p>"

    for page_id in ("", "has spaces", "has.dots", "has/slash", "ümlaut", "a&b", 'quote"'):
        try:
            web.register_page(page_id, "Invalid", handler=page_handler)
        except ValueError as err:
            assert "letters, numbers, underscores or hyphens" in str(err)
        else:
            raise AssertionError("Invalid page ID was accepted: {!r}".format(page_id))

    try:
        web.register_page("bad_icon", "Bad icon", "bad icon", handler=page_handler)
    except ValueError as err:
        assert "Material Design Icons" in str(err)
    else:
        raise AssertionError("An unsafe icon name should be rejected")

    web.register_page("valid-Page_123", "Valid", handler=page_handler)


def test_plugin_pages_appear_in_navigation_by_id_with_optional_icons():
    """Each plugin page links to the shared /plugin route at Predbat's root depth, chosen by id."""
    menu = get_menu_html(
        False,
        "./dash",
        False,
        "test",
        "",
        "",
        plugin_pages=[
            {"id": "example_page", "title": "Example Plugin Page", "icon": "view-dashboard"},
            {"id": "another", "title": "Another screen", "icon": None},
        ],
    )

    assert 'data-menu="plugins-menu"' in menu
    assert 'href="./plugin?id=example_page"' in menu
    assert "mdi-view-dashboard" in menu
    assert 'href="./plugin?id=another"' in menu
    assert "Another screen" in menu


def test_plugin_menu_is_omitted_when_no_pages_are_registered():
    """No Plugins menu is shown when no plugin has registered a page."""
    menu = get_menu_html(False, "./dash", False, "test", "", "", plugin_pages=[])
    assert 'data-menu="plugins-menu"' not in menu


def test_plugin_page_fragment_uses_predbat_page_shell():
    """The page chosen by ?id= is wrapped in the classic header, with the API helper before the fragment."""
    web = make_web()
    seen = {}

    async def page_handler(request):
        seen["month"] = request.query.get("month")
        return "<section><h1>Plugin content</h1></section>"

    web.get_header = lambda title: "<!doctype html><html><head><title>" + title + "</title></head><body><nav>Predbat</nav>"
    web.register_page("example_page", "Example Plugin Page", handler=page_handler)

    response = asyncio.run(web.html_plugin_page(plugin_request("?id=example_page&month=3")))

    assert response.status == 200
    assert response.content_type == "text/html"
    assert "<title>Example Plugin Page</title>" in response.text
    assert "<nav>Predbat</nav>" in response.text
    assert '<main class="plugin-page-content">' + PLUGIN_API_HELPER + "<section><h1>Plugin content</h1></section></main>" in response.text
    assert response.text.endswith("</body></html>")
    assert seen["month"] == "3"


def test_plugin_api_helper_is_static_and_resolves_from_the_page_url():
    """The helper takes nothing from the request: the browser resolves the root, ingress prefix included."""
    assert 'new URL("./",location.href).pathname' in PLUGIN_API_HELPER
    assert "X-Ingress" not in PLUGIN_API_HELPER
    assert PLUGIN_API_HELPER.startswith("<script>") and PLUGIN_API_HELPER.endswith("</script>")


def test_plugin_page_rejects_unknown_or_missing_page_id():
    """An unregistered or absent page id is a 404, not a handler call."""
    web = make_web()
    web.get_header = lambda title: "<html><head></head><body>"
    for query in ("?id=missing", ""):
        response = asyncio.run(web.html_plugin_page(plugin_request(query)))
        assert response.status == 404, query


def test_plugin_page_rejects_non_html_response():
    """A handler that returns a non-HTML response breaks the fragment contract."""
    web_interface = make_web()

    async def page_handler(request):
        return aiohttp_web.Response(text="not html", content_type="application/json")

    web_interface.register_page("example", "Example", handler=page_handler)
    response = asyncio.run(web_interface.html_plugin_page(plugin_request("?id=example")))
    assert response.status == 500


def test_plugin_page_rejects_complete_html_documents():
    """A handler that returns a whole document, not a fragment, is rejected."""
    web_interface = make_web()

    async def page_handler(request):
        return "<!doctype html><html><head></head><body>not a fragment</body></html>"

    web_interface.register_page("example", "Example", handler=page_handler)
    response = asyncio.run(web_interface.html_plugin_page(plugin_request("?id=example")))

    assert response.status == 500
    assert "return a fragment" in response.text


def run_plugin_pages_tests(my_predbat=None):
    """Run plugin page tests through Predbat's standard test registry."""
    import inspect
    import sys

    module = sys.modules[__name__]
    tests = [obj for name in dir(module) if name.startswith("test_") and callable(obj := getattr(module, name))]
    for test_func in tests:
        try:
            if inspect.signature(test_func).parameters:
                test_func(my_predbat)
            else:
                test_func()
        except Exception as err:
            print("  FAIL: {}: {}".format(test_func.__name__, err))
            import traceback

            traceback.print_exc()
            return True
        print("  OK: {}".format(test_func.__name__))
    return False
