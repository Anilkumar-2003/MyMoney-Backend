"""Lightweight in-memory MongoDB test double for automated offline unit tests.

Avoids touching any live or production MongoDB Atlas database during unit test runs.
"""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import re

from bson import ObjectId
from bson.decimal128 import Decimal128


def _to_decimal(val):
    if isinstance(val, Decimal128):
        return val.to_decimal()
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


def _matches_filter(doc: dict, query: dict) -> bool:
    for key, condition in query.items():
        val = doc.get(key)
        if isinstance(condition, dict):
            if '$gte' in condition and not (val is not None and val >= condition['$gte']):
                return False
            if '$lt' in condition and not (val is not None and val < condition['$lt']):
                return False
            if '$lte' in condition and not (val is not None and val <= condition['$lte']):
                return False
            if '$gt' in condition and not (val is not None and val > condition['$gt']):
                return False
        elif isinstance(condition, re.Pattern):
            if not (isinstance(val, str) and condition.search(val)):
                return False
        else:
            if val != condition:
                return False
    return True


class _FakeCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, key_list):
        docs = list(self._docs)
        for field, direction in reversed(key_list):
            docs.sort(key=lambda d: d.get(field), reverse=(direction == -1))
        self._docs = docs
        return self

    def skip(self, count: int):
        self._docs = self._docs[count:]
        return self

    def limit(self, count: int):
        self._docs = self._docs[:count]
        return self

    def __iter__(self):
        return iter(deepcopy(self._docs))


class _InsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class _InsertManyResult:
    def __init__(self, inserted_ids):
        self.inserted_ids = inserted_ids


class _UpdateResult:
    def __init__(self, matched_count, modified_count):
        self.matched_count = matched_count
        self.modified_count = modified_count


class _DeleteResult:
    def __init__(self, deleted_count):
        self.deleted_count = deleted_count


class InMemoryCollection:
    def __init__(self, name: str):
        self.name = name
        self._docs: list[dict] = []
        self._indexes: dict[str, dict] = {}

    def create_index(self, keys, unique=False, name=None):
        idx_name = name or '_'.join(f'{k}_{d}' for k, d in keys)
        self._indexes[idx_name] = {'keys': keys, 'unique': unique}
        return idx_name

    def find_one(self, query=None):
        query = query or {}
        for doc in self._docs:
            if _matches_filter(doc, query):
                return deepcopy(doc)
        return None

    def find(self, query=None):
        query = query or {}
        matched = [doc for doc in self._docs if _matches_filter(doc, query)]
        return _FakeCursor(matched)

    def count_documents(self, query=None):
        query = query or {}
        return sum(1 for doc in self._docs if _matches_filter(doc, query))

    def insert_one(self, doc):
        copy_doc = deepcopy(doc)
        if '_id' not in copy_doc:
            copy_doc['_id'] = ObjectId()
        self._docs.append(copy_doc)
        return _InsertResult(copy_doc['_id'])

    def insert_many(self, docs):
        ids = []
        for doc in docs:
            res = self.insert_one(doc)
            ids.append(res.inserted_id)
        return _InsertManyResult(ids)

    def update_one(self, query, update):
        for idx, doc in enumerate(self._docs):
            if _matches_filter(doc, query):
                if '$set' in update:
                    for k, v in update['$set'].items():
                        self._docs[idx][k] = deepcopy(v)
                return _UpdateResult(1, 1)
        return _UpdateResult(0, 0)

    def delete_one(self, query):
        for idx, doc in enumerate(self._docs):
            if _matches_filter(doc, query):
                del self._docs[idx]
                return _DeleteResult(1)
        return _DeleteResult(0)

    def aggregate(self, pipeline):
        docs = [deepcopy(d) for d in self._docs]
        for stage in pipeline:
            if '$match' in stage:
                docs = [d for d in docs if _matches_filter(d, stage['$match'])]
            elif '$group' in stage:
                spec = stage['$group']
                id_expr = spec['_id']
                groups = {}
                for d in docs:
                    if id_expr is None:
                        key = None
                    elif isinstance(id_expr, str) and id_expr.startswith('$'):
                        key = d.get(id_expr[1:])
                    elif isinstance(id_expr, dict) and '$month' in id_expr:
                        dt = d.get(id_expr['$month'][1:])
                        key = dt.month if isinstance(dt, datetime) else None
                    else:
                        key = id_expr

                    if key not in groups:
                        groups[key] = {'_id': key}
                        for out_field, agg_op in spec.items():
                            if out_field != '_id' and '$sum' in agg_op:
                                groups[key][out_field] = Decimal('0.00')

                    for out_field, agg_op in spec.items():
                        if out_field != '_id' and '$sum' in agg_op:
                            sum_target = agg_op['$sum']
                            if isinstance(sum_target, str) and sum_target.startswith('$'):
                                groups[key][out_field] += _to_decimal(d.get(sum_target[1:], 0))
                            else:
                                groups[key][out_field] += _to_decimal(sum_target)

                result_rows = []
                for row in groups.values():
                    converted = {'_id': row['_id']}
                    for k, v in row.items():
                        if k != '_id':
                            converted[k] = Decimal128(v.quantize(Decimal('0.01')))
                    result_rows.append(converted)
                docs = result_rows
            elif '$sort' in stage:
                for field, direction in reversed(list(stage['$sort'].items())):
                    docs.sort(key=lambda d: d.get(field), reverse=(direction == -1))
        return docs


class InMemoryDatabase:
    def __init__(self, name: str):
        self.name = name
        self._collections: dict[str, InMemoryCollection] = {}

    def list_collection_names(self):
        return list(self._collections.keys())

    def create_collection(self, name: str, validator=None):
        if name not in self._collections:
            self._collections[name] = InMemoryCollection(name)
        return self._collections[name]

    def __getitem__(self, name: str):
        if name not in self._collections:
            self._collections[name] = InMemoryCollection(name)
        return self._collections[name]


class _AdminDB:
    def command(self, name: str):
        if name == 'ping':
            return {'ok': 1.0}
        return {'ok': 1.0}


class InMemoryMongoClient:
    def __init__(self):
        self.admin = _AdminDB()
        self._dbs: dict[str, InMemoryDatabase] = {}

    def __getitem__(self, name: str):
        if name not in self._dbs:
            self._dbs[name] = InMemoryDatabase(name)
        return self._dbs[name]

    def close(self):
        self._dbs.clear()
