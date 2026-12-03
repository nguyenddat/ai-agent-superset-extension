import json
import unittest

from superset.app import create_app
from superset.extensions import appbuilder


class PermissionPickerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.context = cls.app.app_context()
        cls.context.push()
        cls.admin = appbuilder.sm.find_user(username="admin")
        assert cls.admin is not None, "The local simulation needs its bootstrap admin"

    @classmethod
    def tearDownClass(cls):
        cls.context.pop()

    def setUp(self):
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["_user_id"] = str(self.admin.id)
            session["_fresh"] = True

    def query(self, **query):
        response = self.client.get(
            "/api/v1/security/permissions-resources/", query_string={"q": json.dumps(query)},
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    def test_picker_searches_both_related_names(self):
        for column, value, relation in (
            ("view_menu.name", "weather", "view_menu"),
            ("permission.name", "database_access", "permission"),
        ):
            with self.subTest(column=column):
                result = self.query(page=0, page_size=1000, filters=[{"col": column, "opr": "ct", "value": value}])
                self.assertGreater(result["count"], 0)
                self.assertTrue(all(value in item[relation]["name"].lower() for item in result["result"]))

    def test_picker_loads_selected_ids_and_pages(self):
        first = self.query(page=0, page_size=1, order_column="id", order_direction="asc")
        second = self.query(page=1, page_size=1, order_column="id", order_direction="asc")
        self.assertNotEqual(first["ids"], second["ids"])
        selected = self.query(filters=[{"col": "id", "opr": "in", "value": first["ids"]}])
        self.assertEqual(selected["ids"], first["ids"])

    def test_unknown_search_and_anonymous_access(self):
        result = self.query(filters=[{"col": "view_menu.name", "opr": "ct", "value": "no-such-resource-91827"}])
        self.assertEqual(result["count"], 0)
        with self.app.app_context():
            response = self.app.test_client().get("/api/v1/security/permissions-resources/")
        self.assertIn(response.status_code, (401, 403, 302))


if __name__ == "__main__":
    unittest.main()
