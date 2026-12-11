"""Форма відповіді GET /api/pos/menu.

Ендпоінт описаний `response_model`, тож потрапляє в OpenAPI-схему, а з неї генеруються типи
для перевірки контракту web-pos (див. contracts/README.md). Ці тести фіксують саму форму.
"""

STAFF = {
    "id": 7,
    "telegram_id": 555,
    "role": "waiter",
    "location_id": 1,
    "is_active": True,
    "staff_name": "Тест",
    "location_name": "Urban Pizza",
    "full_name": "Тест Співробітник",
    "phone": "+380501112233",
    "token_version": 0,
}

CATEGORY = {"id": 1, "name": "Піца", "icon": None, "parent_id": None, "sort_order": 1}

PRODUCT = {
    "id": 10,
    "category_id": 1,
    "name": "Маргарита",
    "description": None,
    "image_url": "/uploads/margherita.jpg",
    "is_available": True,
    "sort_order": 1,
}

VARIANT = {
    "id": 100,
    "product_id": 10,
    "label": "30 см",
    "price": 180.0,
    "weight": None,
    "is_available": True,
    "sort_order": 1,
}

OPTION_ROW = {
    "product_id": 10,
    "group_id": 5,
    "group_name": "Соуси",
    "min_select": 0,
    "max_select": 2,
    "free_count": 1,
    "option_item_id": 50,
    "variant_id": 200,
    "price_delta": 15.0,
    "option_name": "Часниковий",
}


async def _get_menu(async_client, mock_db_conn, *, products, variants, options, categories=None):
    mock_db_conn.fetchrow.return_value = STAFF
    mock_db_conn.fetch.side_effect = [categories or [CATEGORY], products, variants, options]
    return await async_client.get("/api/pos/menu?location_id=1")


class TestPosMenuShape:
    async def test_nested_structure_matches_contract(self, async_client, mock_db_conn):
        res = await _get_menu(
            async_client, mock_db_conn, products=[PRODUCT], variants=[VARIANT], options=[OPTION_ROW]
        )

        assert res.status_code == 200
        assert res.json() == [
            {
                **CATEGORY,
                "products": [
                    {
                        **PRODUCT,
                        "variants": [VARIANT],
                        "option_groups": [
                            {
                                "group_id": 5,
                                "name": "Соуси",
                                "min_select": 0,
                                "max_select": 2,
                                "free_count": 1,
                                "items": [{"id": 50, "variant_id": 200, "name": "Часниковий", "price": 15.0}],
                            }
                        ],
                    }
                ],
            }
        ]

    async def test_product_without_variants_and_options_gets_empty_lists(self, async_client, mock_db_conn):
        res = await _get_menu(async_client, mock_db_conn, products=[PRODUCT], variants=[], options=[])

        product = res.json()[0]["products"][0]
        assert product["variants"] == []
        assert product["option_groups"] == []

    async def test_category_without_products_is_returned_empty(self, async_client, mock_db_conn):
        res = await _get_menu(async_client, mock_db_conn, products=[], variants=[], options=[])

        assert res.json() == [{**CATEGORY, "products": []}]

    async def test_extra_database_columns_do_not_leak(self, async_client, mock_db_conn):
        """response_model обрізає все, чого немає в схемі: нова колонка в SELECT не стане публічною мимоволі."""
        res = await _get_menu(
            async_client,
            mock_db_conn,
            products=[{**PRODUCT, "cost_price": 42.0}],
            variants=[{**VARIANT, "supplier_code": "X-1"}],
            options=[],
        )

        product = res.json()[0]["products"][0]
        assert "cost_price" not in product
        assert "supplier_code" not in product["variants"][0]
