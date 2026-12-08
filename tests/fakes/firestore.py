"""
In-memory stand-in for ``google.cloud.firestore.Client``.

It implements only the API surface ``backend.services.storage.firestore`` uses:

- ``client.collection(name)`` -> collection
- ``collection.document(id)`` -> document reference with ``get / set / create / update / delete``
- ``collection.where(filter=FieldFilter(...))`` or ``where(field, "==", value)``, ``order_by``, ``limit``, ``stream``
- snapshots with ``exists``, ``id`` and ``to_dict()``
- ``firestore.Increment`` inside ``update()``; ``create()`` on an existing id raises ``AlreadyExists``

To stay honest it also mimics a few server rules that the real service enforces and a naive
fake would silently accept: document ids may not contain '/' or match ``__.*__``, integers must
fit in int64, stored data is copied (no shared mutable state), ``update()`` on a missing document
raises ``NotFound``, and any query needing a composite index raises ``FailedPrecondition``.
Every query is recorded in ``client.queries`` so tests can assert how the backend reads.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from google.api_core.exceptions import AlreadyExists, FailedPrecondition, NotFound
from google.cloud.firestore import FieldFilter, Increment, Query

_RESERVED_ID = re.compile(r"^__.*__$")
_INT64_MIN, _INT64_MAX = -(2**63), 2**63 - 1


def _check_doc_id(doc_id: str) -> None:
    if not doc_id or "/" in doc_id or doc_id in {".", ".."} or _RESERVED_ID.match(doc_id) or len(doc_id.encode()) > 1500:
        raise ValueError(f"Invalid Firestore document id: {doc_id!r}")


def _check_value(value: Any) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, int) and not _INT64_MIN <= value <= _INT64_MAX:
        raise OverflowError(f"Integer {value} does not fit in a Firestore int64.")
    if isinstance(value, dict):
        for item in value.values():
            _check_value(item)
    if isinstance(value, list):
        for item in value:
            _check_value(item)


def _plain(data: dict[str, Any]) -> dict[str, Any]:
    for key, value in data.items():
        if isinstance(value, Increment):
            raise TypeError(f"Increment is only supported in update() in this fake (field {key!r}).")
        _check_value(value)
    return copy.deepcopy(data)


class FakeSnapshot:
    """Result of ``DocumentReference.get()`` / ``Query.stream()``."""

    def __init__(self, doc_id: str, data: dict[str, Any] | None) -> None:
        self.id = doc_id
        self._data = copy.deepcopy(data)

    @property
    def exists(self) -> bool:
        return self._data is not None

    def to_dict(self) -> dict[str, Any] | None:
        return copy.deepcopy(self._data)


class FakeDocumentReference:
    """A single document path inside a fake collection."""

    def __init__(self, collection: FakeCollection, doc_id: str) -> None:
        _check_doc_id(doc_id)
        self._collection = collection
        self.id = doc_id

    @property
    def _docs(self) -> dict[str, dict[str, Any]]:
        return self._collection.docs

    def get(self) -> FakeSnapshot:
        return FakeSnapshot(self.id, self._docs.get(self.id))

    def set(self, data: dict[str, Any]) -> None:
        self._docs[self.id] = _plain(data)

    def create(self, data: dict[str, Any]) -> None:
        if self.id in self._docs:
            raise AlreadyExists(f"Document already exists: {self._collection.name}/{self.id}")
        self._docs[self.id] = _plain(data)

    def update(self, data: dict[str, Any]) -> None:
        if self.id not in self._docs:
            raise NotFound(f"No document to update: {self._collection.name}/{self.id}")
        doc = self._docs[self.id]
        for key, value in data.items():
            if isinstance(value, Increment):
                doc[key] = doc.get(key, 0) + value.value
            else:
                _check_value(value)
                doc[key] = copy.deepcopy(value)

    def delete(self) -> None:
        self._docs.pop(self.id, None)


@dataclass(frozen=True)
class FakeQuery:
    """Immutable query builder; each call returns a refined copy, like the real SDK."""

    collection: FakeCollection
    filters: tuple[tuple[str, str, Any], ...] = ()
    orders: tuple[tuple[str, str], ...] = ()
    max_results: int | None = None

    def where(
        self,
        field_path: str | None = None,
        op_string: str | None = None,
        value: Any = None,
        *,
        filter: FieldFilter | None = None,
    ) -> FakeQuery:
        if filter is not None:
            field_path, op_string, value = filter.field_path, filter.op_string, filter.value
        if op_string != "==" or field_path is None:
            raise NotImplementedError(f"Fake supports only equality filters, got {op_string!r}.")
        return FakeQuery(self.collection, (*self.filters, (field_path, op_string, value)), self.orders, self.max_results)

    def order_by(self, field_path: str, direction: str = Query.ASCENDING) -> FakeQuery:
        return FakeQuery(self.collection, self.filters, (*self.orders, (field_path, direction)), self.max_results)

    def limit(self, count: int) -> FakeQuery:
        return FakeQuery(self.collection, self.filters, self.orders, count)

    def _check_indexes(self) -> None:
        """Equality filters on several fields, or a filter plus order_by, need a composite index."""
        filter_fields = {f for f, _, _ in self.filters}
        order_fields = {f for f, _ in self.orders}
        if len(filter_fields) > 1 or len(order_fields) > 1 or (filter_fields and order_fields - filter_fields):
            raise FailedPrecondition("The query requires an index (composite index not deployed).")

    def stream(self) -> list[FakeSnapshot]:
        self._check_indexes()
        self.collection.client.queries.append(self)
        rows = [
            (doc_id, data) for doc_id, data in self.collection.docs.items() if all(data.get(f) == v for f, _, v in self.filters)
        ]
        for field_path, direction in reversed(self.orders):
            rows = [r for r in rows if field_path in r[1]]  # Firestore omits docs missing an ordered field
            rows.sort(key=lambda r, fp=field_path: r[1][fp], reverse=direction == Query.DESCENDING)
        if self.max_results is not None:
            rows = rows[: self.max_results]
        return [FakeSnapshot(doc_id, data) for doc_id, data in rows]


@dataclass(eq=False)
class FakeCollection:
    """A top-level collection: a mapping of document id -> stored fields."""

    client: FakeFirestoreClient
    name: str
    docs: dict[str, dict[str, Any]] = field(default_factory=dict)

    def document(self, document_id: str) -> FakeDocumentReference:
        return FakeDocumentReference(self, document_id)

    def _query(self) -> FakeQuery:
        return FakeQuery(self)

    def where(
        self, field_path: str | None = None, op_string: str | None = None, value: Any = None, *, filter: Any = None
    ) -> FakeQuery:
        return self._query().where(field_path, op_string, value, filter=filter)

    def order_by(self, field_path: str, direction: str = Query.ASCENDING) -> FakeQuery:
        return self._query().order_by(field_path, direction=direction)

    def limit(self, count: int) -> FakeQuery:
        return self._query().limit(count)

    def stream(self) -> list[FakeSnapshot]:
        return self._query().stream()


class FakeFirestoreClient:
    """In-memory Firestore database holding top-level collections."""

    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}
        self.queries: list[FakeQuery] = []

    def collection(self, name: str) -> FakeCollection:
        if name not in self.collections:
            self.collections[name] = FakeCollection(self, name)
        return self.collections[name]

    def docs(self, name: str) -> dict[str, dict[str, Any]]:
        """Raw stored documents of a collection (test inspection helper)."""
        return self.collection(name).docs
