from sqlalchemy import select

from app.catalog.model import Catalog
from app.dao.base import BaseDAO
from app.database import async_session
from app.elastic import es, INDEX_NAME
from app.products.model import Product


class ProductDAO(BaseDAO):
    model = Product

    @classmethod
    async def find_by_category(cls, catalog_id: int):
        async with async_session() as session:
            query = select(cls.model).where(cls.model.catalog_id == catalog_id)
            res = await session.execute(query)
            return res.scalars().all()

    @classmethod
    async def product_find_all(cls, limit: int = 10, offset: int = 0):
        async with async_session() as session:
            query = select(cls.model).limit(limit).offset(offset)
            res = await session.execute(query)
            return res.scalars().all()

    @classmethod
    async def index_product(cls, product: Product):
        doc = {
            "id": product.id,
            "name": product.name,
            "price": product.price,
            "description": product.description,
            "catalog_id": product.catalog_id,
            "count": product.count,
            "product_images": product.product_images
        }

        await es.index(
            index=INDEX_NAME,
            id=product.id,
            document=doc
        )

    @classmethod
    async def search_products(
            cls,
            query: str = None,
            catalog_id: int = None,
            price_min: int = None,
            price_max: int = None,
            count_min: int = None,
            count_max: int = None,
            limit: int = 10
    ):
        must_clause = []
        filter_clause = []

        # full-text поиск
        if query:
            must_clause.append({
                "multi_match": {
                    "query": query,
                    "fields": ["name^3", "description"],  # name важнее
                    "fuzziness": "AUTO"
                }
            })

        # динамические фильтры
        field_filters = {
            "catalog_id": catalog_id,
            "price": {"gte": price_min, "lte": price_max} if price_min or price_max else None,
            "count": {"gte": count_min, "lte": count_max} if count_min or count_max else None
        }

        for field, value in field_filters.items():
            if value is not None:
                if isinstance(value, dict):
                    filter_clause.append({
                        "range": {field: {k: v for k, v in value.items() if v is not None}}
                    })
                else:
                    filter_clause.append({"term": {field: value}})

        body = {
            "query": {
                "bool": {
                    "must": must_clause if must_clause else {"match_all": {}},
                    "filter": filter_clause
                }
            },
            "size": limit,
            "track_total_hits": True,
            "aggs": {
                "by_catalog": {"terms": {"field": "catalog_id"}},
                "price_stats": {"stats": {"field": "price"}}
            }
        }

        response = await es.search(index=INDEX_NAME, body=body)

        results = [hit["_source"] for hit in response["hits"]["hits"]]
        aggregations = response.get("aggregations", {})

        return {
            "results": results,
            "aggregations": aggregations,
            "total": response["hits"]["total"]["value"]
        }

