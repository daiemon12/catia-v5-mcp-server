"""catia_new_part applies its name through the root product's PartNumber (#30)."""

from types import SimpleNamespace

from catia_mcp.tools.document import DocumentTools


class FakePartDocument:
    """PartNumber drives the document and part names, as on V5R19."""

    def __init__(self, number, reject=False):
        self._number = number
        self._reject = reject
        self.Product = self

    @property
    def PartNumber(self):
        return self._number

    @PartNumber.setter
    def PartNumber(self, value):
        if self._reject:
            raise RuntimeError("rejected")
        self._number = value

    @property
    def Name(self):
        return f"{self._number}.CATPart"

    @property
    def Part(self):
        return SimpleNamespace(Name=self._number)


class FakeDocuments:
    def __init__(self, open_numbers=(), reject=False):
        self.items = [FakePartDocument(number) for number in open_numbers]
        self.reject = reject

    @property
    def Count(self):
        return len(self.items)

    def Item(self, index):
        return self.items[index - 1]

    def Add(self, kind):
        assert kind == "Part"
        doc = FakePartDocument(f"Part{len(self.items) + 1}", self.reject)
        self.items.append(doc)
        return doc


def new_part(documents, **arguments):
    conn = SimpleNamespace(
        documents=documents, ensure_connected=lambda: None, refresh_display=lambda: None
    )
    return DocumentTools(conn).execute("catia_new_part", arguments)


def test_name_is_applied_as_part_number():
    documents = FakeDocuments()
    assert new_part(documents, name="Bracket") == "Created new Part document: 'Bracket'"
    assert documents.Item(1).PartNumber == "Bracket"


def test_name_of_an_open_part_is_not_applied():
    documents = FakeDocuments(open_numbers=["Bracket"])
    message = new_part(documents, name="Bracket")
    assert "'Part2'" in message
    assert "already used by an open Part" in message
    assert documents.Item(2).PartNumber == "Part2"


def test_rejected_name_is_reported_and_default_kept():
    message = new_part(FakeDocuments(reject=True), name="Bracket")
    assert "'Part1'" in message
    assert "not supported by this CATIA version" in message


def test_without_name_the_default_is_kept():
    assert new_part(FakeDocuments()) == "Created new Part document: 'Part1'"
