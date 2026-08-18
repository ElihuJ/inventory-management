"""
Tests for restocking API endpoints (recommendations and submitted orders).
"""
import pytest


class TestRestockRecommendationsEndpoint:
    """Test suite for the restock recommendations endpoint."""

    def test_get_recommendations_default_budget(self, client):
        """Test getting recommendations with no budget returns an empty allocation."""
        response = client.get("/api/restocking/recommendations")
        assert response.status_code == 200

        data = response.json()
        assert "items" in data
        assert "total_cost" in data
        assert "remaining_budget" in data
        assert isinstance(data["items"], list)
        assert data["items"] == []
        assert data["total_cost"] == 0
        assert data["remaining_budget"] == 0

    def test_recommendations_never_exceed_budget(self, client):
        """Test that recommended items never cost more than the given budget."""
        response = client.get("/api/restocking/recommendations?budget=5000")
        assert response.status_code == 200

        data = response.json()
        assert data["total_cost"] <= 5000
        assert abs(data["total_cost"] + data["remaining_budget"] - 5000) < 0.01

        calculated_total = sum(item["line_total"] for item in data["items"])
        assert abs(calculated_total - data["total_cost"]) < 0.01

    def test_higher_budget_yields_more_or_equal_items(self, client):
        """Test that increasing the budget never reduces the number of recommended items."""
        small_response = client.get("/api/restocking/recommendations?budget=500")
        large_response = client.get("/api/restocking/recommendations?budget=50000")

        small_items = small_response.json()["items"]
        large_items = large_response.json()["items"]

        assert len(large_items) >= len(small_items)

    def test_recommendation_items_structure(self, client):
        """Test that recommendation items have the expected fields and types."""
        response = client.get("/api/restocking/recommendations?budget=50000")
        data = response.json()
        assert len(data["items"]) > 0

        for item in data["items"]:
            assert "sku" in item
            assert "name" in item
            assert "category" in item
            assert "warehouse" in item
            assert "current_demand" in item
            assert "forecasted_demand" in item
            assert "trend" in item
            assert "unit_cost" in item
            assert "recommended_quantity" in item
            assert "line_total" in item
            assert isinstance(item["recommended_quantity"], int)
            assert item["recommended_quantity"] > 0
            assert abs(item["line_total"] - item["recommended_quantity"] * item["unit_cost"]) < 0.01

    def test_recommendations_ranked_by_demand_growth(self, client):
        """Test that items are recommended in descending order of demand growth."""
        response = client.get("/api/restocking/recommendations?budget=50000")
        data = response.json()
        assert len(data["items"]) > 1

        gaps = [item["forecasted_demand"] - item["current_demand"] for item in data["items"]]
        assert gaps == sorted(gaps, reverse=True)

    def test_recommendations_exclude_flat_or_declining_demand(self, client):
        """Test that items with no forecasted growth are never recommended."""
        response = client.get("/api/restocking/recommendations?budget=1000000")
        data = response.json()

        for item in data["items"]:
            assert item["forecasted_demand"] > item["current_demand"]

    def test_zero_budget_returns_no_items(self, client):
        """Test that a zero budget recommends nothing."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["items"] == []
        assert data["total_cost"] == 0


class TestCreateRestockOrderEndpoint:
    """Test suite for submitting a restocking order."""

    def test_create_order_from_recommendations(self, client):
        """Test that an order can be created from recommended items."""
        rec_response = client.get("/api/restocking/recommendations?budget=5000")
        items = rec_response.json()["items"]
        assert len(items) > 0

        payload = {
            "budget": 5000,
            "items": [
                {
                    "sku": item["sku"],
                    "name": item["name"],
                    "category": item["category"],
                    "quantity": item["recommended_quantity"],
                    "unit_cost": item["unit_cost"],
                }
                for item in items
            ],
        }

        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 200

        order = response.json()
        assert "id" in order
        assert "order_number" in order
        assert order["budget"] == 5000
        assert order["status"] == "Processing"
        assert len(order["items"]) == len(items)

    def test_create_order_total_cost_calculation(self, client):
        """Test that total_cost is computed server-side from item quantity and unit cost."""
        payload = {
            "budget": 1000,
            "items": [
                {"sku": "TEST-1", "name": "Test Item", "category": "Sensors", "quantity": 10, "unit_cost": 25.5},
            ],
        }

        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 200

        order = response.json()
        assert abs(order["total_cost"] - 255.0) < 0.01
        assert abs(order["items"][0]["line_total"] - 255.0) < 0.01

    def test_create_order_lead_time_matches_category(self, client):
        """Test that lead_time_days is looked up per category (Sensors = 8 days)."""
        payload = {
            "budget": 1000,
            "items": [
                {"sku": "TEST-2", "name": "Test Sensor", "category": "Sensors", "quantity": 5, "unit_cost": 10.0},
            ],
        }

        response = client.post("/api/restocking/orders", json=payload)
        order = response.json()

        assert order["lead_time_days"] == 8

    def test_create_order_lead_time_uses_slowest_category(self, client):
        """Test that lead_time_days is the max across all categories in a multi-item order."""
        payload = {
            "budget": 5000,
            "items": [
                {"sku": "TEST-3", "name": "Test Board", "category": "Circuit Boards", "quantity": 5, "unit_cost": 10.0},
                {"sku": "TEST-4", "name": "Test Actuator", "category": "Actuators", "quantity": 5, "unit_cost": 10.0},
            ],
        }

        response = client.post("/api/restocking/orders", json=payload)
        order = response.json()

        # Circuit Boards = 7 days, Actuators = 12 days -> bottleneck is 12
        assert order["lead_time_days"] == 12

    def test_create_order_expected_delivery_matches_lead_time(self, client):
        """Test that expected_delivery is submitted_date + lead_time_days."""
        from datetime import date, timedelta

        payload = {
            "budget": 1000,
            "items": [
                {"sku": "TEST-5", "name": "Test Controller", "category": "Controllers", "quantity": 5, "unit_cost": 10.0},
            ],
        }

        response = client.post("/api/restocking/orders", json=payload)
        order = response.json()

        submitted = date.fromisoformat(order["submitted_date"])
        expected_delivery = date.fromisoformat(order["expected_delivery"])
        assert (expected_delivery - submitted).days == order["lead_time_days"]

    def test_create_order_with_no_items_fails(self, client):
        """Test that submitting an order with an empty items list returns a 400."""
        payload = {"budget": 1000, "items": []}

        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400

        data = response.json()
        assert "detail" in data


class TestGetRestockOrdersEndpoint:
    """Test suite for listing submitted restocking orders."""

    def test_get_restock_orders_returns_list(self, client):
        """Test that submitted orders are returned as a list."""
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_submitted_order_appears_in_listing(self, client):
        """Test that an order created via POST shows up in the GET listing."""
        payload = {
            "budget": 1000,
            "items": [
                {"sku": "TEST-6", "name": "Test Power Supply", "category": "Power Supplies", "quantity": 5, "unit_cost": 10.0},
            ],
        }

        create_response = client.post("/api/restocking/orders", json=payload)
        created_order = create_response.json()

        list_response = client.get("/api/restocking/orders")
        all_orders = list_response.json()

        order_ids = [order["id"] for order in all_orders]
        assert created_order["id"] in order_ids
