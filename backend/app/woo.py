"""Talks to the WordPress / WooCommerce store.

One WordPress "application password" is used for both APIs:
    /wp-json/wp/v2/media     uploads images
    /wp-json/wc/v3/products  creates or updates products
"""
import html
from urllib.parse import urlparse

import httpx


class WooError(Exception):
    pass


def check_url(url: str) -> str:
    """Passwords must travel over https. http is allowed only for a store on this computer."""
    url = url.strip().rstrip("/")
    parsed = urlparse(url)
    local = parsed.hostname in ("localhost", "127.0.0.1")
    if not parsed.hostname or parsed.username or parsed.query or not (
        parsed.scheme == "https" or (parsed.scheme == "http" and local)
    ):
        raise WooError("The store address must start with https://")
    return url


class WooClient:
    def __init__(self, url: str, username: str, password: str):
        self.http = httpx.Client(
            base_url=check_url(url) + "/wp-json", auth=(username, password), timeout=60,
        )

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.http.close()

    def call(self, method: str, path: str, **kwargs):
        try:
            response = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise WooError(f"Could not reach the store: {type(exc).__name__}") from exc
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.is_success and data is not None:
            return data
        if response.is_redirect:
            raise WooError("The store redirected us. Check www / non-www in the store address.")
        if not isinstance(data, dict):
            raise WooError(f"The store did not answer like WordPress (HTTP {response.status_code}).")
        error = WooError(html.unescape(str(data.get("message", "")))[:300] or f"HTTP {response.status_code}")
        error.code, error.data = data.get("code"), data.get("data")
        raise error

    def test(self) -> str:
        """Check the login and that this user may upload images and manage products."""
        user = self.call("GET", "/wp/v2/users/me", params={"context": "edit"})
        rights = user.get("capabilities", {})
        if not rights.get("upload_files") or not rights.get("manage_woocommerce"):
            raise WooError("This user needs the Administrator or Shop manager role.")
        self.call("GET", "/wc/v3/products", params={"per_page": 1})
        return user["name"]

    def category_id(self, name: str) -> int:
        """Reuse a category with the same name (ignoring upper/lower case), else create it."""
        wanted = name.strip().casefold()
        found = self.call("GET", "/wc/v3/products/categories", params={"search": name, "per_page": 100})
        for category in found:
            if html.unescape(category["name"]).strip().casefold() == wanted:
                return category["id"]
        try:
            return self.call("POST", "/wc/v3/products/categories", json={"name": name})["id"]
        except WooError as exc:
            data = getattr(exc, "data", None)
            if getattr(exc, "code", "") == "term_exists" and data and data.get("resource_id"):
                return data["resource_id"]
            raise

    def upload_image(self, data: bytes, filename: str, alt: str) -> int:
        media = self.call(
            "POST", "/wp/v2/media",
            files={"file": (filename, data, "image/jpeg")}, data={"alt_text": alt, "title": alt},
        )
        return media["id"]

    def save_product(self, sku: str, known_id: int | None, body: dict) -> dict:
        """Update the product if it is already in the store, else create it."""
        if known_id:
            try:
                return self.call("PUT", f"/wc/v3/products/{known_id}", json=body)
            except WooError as exc:
                if getattr(exc, "code", "") != "woocommerce_rest_product_invalid_id":
                    raise  # only carry on if someone deleted it in the store
        same_sku = [p for p in self.call("GET", "/wc/v3/products", params={"sku": sku}) if p["sku"] == sku]
        if same_sku:
            return self.call("PUT", f"/wc/v3/products/{same_sku[0]['id']}", json=body)
        return self.call("POST", "/wc/v3/products", json=body)


def description_html(text: str, facts: dict) -> str:
    """Plain text -> safe HTML, followed by a list of the visible details."""
    parts = [f"<p>{html.escape(p.strip())}</p>" for p in text.split("\n") if p.strip()]
    rows = [
        f"<li><strong>{html.escape(k.capitalize())}:</strong> {html.escape(str(v))}</li>"
        for k, v in facts.items() if v and str(v).strip().lower() != "not visible"
    ]
    return "\n".join(parts + (["<ul>", *rows, "</ul>"] if rows else []))
