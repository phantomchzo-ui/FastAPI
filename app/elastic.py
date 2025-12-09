from elasticsearch import AsyncElasticsearch
import asyncio

es = AsyncElasticsearch("http://elasticsearch:9200")
INDEX_NAME = "products"

async def init_elasticsearch():
    for _ in range(30):  # максимум 30 попыток
        try:
            if await es.ping():
                break
        except Exception:
            pass
        await asyncio.sleep(1)
    else:
        raise RuntimeError("Elasticsearch не доступен")

    # Создаём индекс только если его нет
    if not await es.indices.exists(index=INDEX_NAME):
        await es.indices.create(
            index=INDEX_NAME,
            body={
                "mappings": {
                    "properties": {
                        "name": {"type": "text"},
                        "description": {"type": "text"},
                        "price": {"type": "integer"},
                        "catalog_id": {"type": "integer"},
                        "count": {"type": "integer"},
                        "product_images": {"type": "keyword"}
                    }
                }
            }
        )
        print(f"Индекс {INDEX_NAME} создан")
    else:
        print(f"Индекс {INDEX_NAME} уже существует")
