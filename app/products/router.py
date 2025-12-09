from elasticsearch import AsyncElasticsearch
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.products.dao import ProductDAO
from app.products.model import Product
from app.products.payment import purchase_product
from app.products.schemas import SProductSchemas, ProductSchemasEmail
from app.tasks.tasks import send_message_access_order
from app.users.dependencies import require_role, get_current_user
from app.users.models import User
from fastapi_cache.decorator import cache

router = APIRouter(prefix='/products',
                   tags=['Products'])

async def create_index_if_not_exists(es: AsyncElasticsearch):
    exists = await es.indices.exists(index="products")
    if not exists:
        await es.indices.create(
            index="products",
            body={
                "settings": {
                    "analysis": {
                        "analyzer": {
                            "autocomplete": {
                                "tokenizer": "autocomplete",
                                "filter": ["lowercase"]
                            }
                        },
                        "tokenizer": {
                            "autocomplete": {
                                "type": "edge_ngram",
                                "min_gram": 2,
                                "max_gram": 20,
                                "token_chars": ["letter", "digit"]
                            }
                        }
                    }
                },
                "mappings": {
                    "properties": {
                        "id": {"type": "integer"},
                        "name": {"type": "text", "analyzer": "autocomplete"},
                        "price": {"type": "integer"},
                        "description": {"type": "text", "analyzer": "standard"},
                        "catalog_id": {"type": "integer"},
                        "count": {"type": "integer"},
                        "product_images": {"type": "keyword"}
                    }
                }
            }
        )
        print("Индекс 'products' создан с edge_ngram")


@router.post("/migrate-products")
async def migrate_products(session: AsyncSession = Depends(get_session)):
    es = AsyncElasticsearch("http://elasticsearch:9200")
    try:
        await create_index_if_not_exists(es)

        # Получаем все продукты из БД
        result = await session.execute(select(Product))
        products = result.scalars().all()

        # Загружаем в Elasticsearch
        for p in products:
            doc = {
                "id": p.id,
                "name": p.name,
                "price": p.price,
                "description": p.description,
                "catalog_id": p.catalog_id,
                "count": p.count,
                "product_images": p.product_images
            }
            await es.index(index="products", id=p.id, document=doc)

        return {"status": "success", "loaded": len(products)}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await es.close()

@router.get('/products')
@cache(expire=60*30)
async def get_products():
    return await ProductDAO.product_find_all(20, 5)

@router.get("/search")
async def search_products(
    q: str = Query(None, description="Поисковый запрос"),
    catalog_id: int = Query(None),
    price_min: int = Query(None),
    price_max: int = Query(None),
    count_min: int = Query(None),
    count_max: int = Query(None),
    limit: int = Query(10)
):
    try:
        result = await ProductDAO.search_products(
            query=q,
            catalog_id=catalog_id,
            price_min=price_min,
            price_max=price_max,
            count_min=count_min,
            count_max=count_max,
            limit=limit
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



@router.get('/by_{catalog_id}')
async def get_products_by_catalog_id(catalog_id:int):
    return await ProductDAO.find_by_category(catalog_id)


@router.post('/add_product')
async def add_product(
    product_data: SProductSchemas,
    user: User = Depends(require_role("admin", "manager"))
):
    return await ProductDAO.add(
        name=product_data.name,
        price=product_data.price,
        description=product_data.description,
        catalog_id=product_data.catalog_id,
        product_images=product_data.product_images
    )

@router.delete('/delete_product/{product_id}')
async def remove_product(product_id:int, user: User = Depends(require_role("admin", "manager"))):
    return await ProductDAO.remove(product_id)

@router.put('/put_products/{product_id}')
async def put_products(product_id:int, product_data: SProductSchemas,
                       user: User = Depends(require_role("admin", "manager"))):
    await ProductDAO.update(product_id, product_data.dict())
    return {"status": "updated"}

@router.post('/{product_id}/buy')
async def buy_product(product_id:int,
                      user: User = Depends(get_current_user)):
    res = await purchase_product(user.id, product_id)

    product = await ProductDAO.find_by_id(product_id)

    if not res["success"]:
        raise HTTPException(status_code=400, detail=res["message"])

    email = 'Phantomchzo@gmail.com'

    product_data = ProductSchemasEmail(
        name=product.name,
        price=product.price,
        description=product.description
    )

    send_message_access_order.delay(email, product_data.model_dump())

    return res

