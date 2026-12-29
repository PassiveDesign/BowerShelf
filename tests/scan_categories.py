"""Invented categories for the rules of a scan: who is asked, and who claims what."""

from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    LookupSpec,
    Text,
    ViewSpec,
)
from bowershelf.lookups.contract import (
    Access,
    Candidate,
    Found,
    LookupProblem,
    Results,
    ShopFind,
    Vendor,
)


def _vendor(key: str) -> Vendor:
    return Vendor(key, key.title(), {}, lambda web: None, image_hosts=(f"{key}.example.test",))


PREFIXED = _vendor("prefixed")
SHARED = _vendor("shared_service")
SHOP = _vendor("shop")


class Service:
    """Answers what it was told to, and counts the questions."""

    def __init__(self, vendor: Vendor) -> None:
        self.vendor = vendor
        self.asked: list[tuple[str, str]] = []
        self.answer: list[Candidate] | LookupProblem = []

    def search(self, access: Access, by: str, text: str) -> Results:
        self.asked.append((by, text))
        if isinstance(self.answer, LookupProblem):
            raise self.answer
        return Results(list(self.answer))

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found:
        raise AssertionError("not asked in these tests")


class Shop:
    vendor = SHOP

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.answer: str | LookupProblem = ""
        self.category = ""

    def find(self, access: Access, code: str) -> ShopFind:
        self.asked.append(code)
        if isinstance(self.answer, LookupProblem):
            raise self.answer
        return ShopFind(self.answer, self.category)


class TitleDetails(Details):
    maker: Text | None = None


class CopyDetails(Details):
    pass


def candidate(ref: str, *formats: str) -> Candidate:
    link = f"https://example.test/{ref}"
    return Candidate(ref, f"Thing {ref}", "", link, formats=list(formats))


def _category(key: str, spec: LookupSpec, *vendors: Vendor) -> Category:
    return Category(
        key=key,
        label=key.title(),
        details_version=1,
        title_details=TitleDetails,
        copy_details=CopyDetails,
        allows_stacks=False,
        barcodes=BarcodePolicy.PRODUCT,
        lookups=(spec,),
        filters=(),
        sorts=(),
        views=ViewSpec(("name",), ("name",), ("owner",), ("name", "owner")),
        vendors=vendors,
    )


class Services:
    def __init__(self) -> None:
        self.prefixed = Service(PREFIXED)
        self.shared = Service(SHARED)
        self.shop = Shop()

    def categories(self) -> list[Category]:
        def flat(key: str, wanted: str) -> Category:
            spec = LookupSpec(
                key,
                "Shared",
                ("text",),
                provider=self.shared,
                scans=(),
                claims=lambda item: wanted in item.formats or "Both" in item.formats,
            )
            return _category(key, spec, SHARED)

        prefixed = LookupSpec(
            "numbers", "Numbers", ("text",), provider=self.prefixed, scans=("978", "979")
        )
        by_name = LookupSpec(
            "names",
            "Names",
            ("text",),
            provider=self.shared,
            shop=self.shop,
            shop_claims=lambda kind: kind == "Toys",
        )
        return [
            _category("printed", prefixed, PREFIXED),
            flat("round", "Round"),
            flat("square", "Square"),
            _category("toy", by_name, SHARED, SHOP),
        ]
