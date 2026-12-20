"""Exercise the real button callbacks without loading Tk or the user's database."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class StringVar:
    def __init__(self, value=""):
        self.value = value
        self.on_write = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in self.on_write:
            callback("", "", "write")

    def trace_add(self, mode, callback):
        assert mode == "write"
        self.on_write.append(callback)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tk = Mock(StringVar=StringVar)
        with patch.dict(sys.modules, tkinter=tk):
            sys.modules.pop("inventory", None)
            import inventory

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = inventory
        inventory.DB = str(Path(directory.name) / "test.db")
        inventory.init_db()
        inventory.add_new_product("A1", "Widget", 10, "Sam")
        # The description is also a valid identifier for an unrelated product.
        inventory.add_new_product("Widget", "Cable", 30, "Lee")
        inventory.start_gui()

        self.buttons = {
            call.kwargs["text"]: call.kwargs["command"]
            for call in tk.ttk.Button.call_args_list
        }
        self.combo = tk.ttk.Combobox.call_args.kwargs
        self.field = self.combo["textvariable"]
        self.query, self.delta, self.person = [
            call.kwargs["textvariable"] for call in tk.ttk.Entry.call_args_list
        ]
        self.result = next(
            call.kwargs["textvariable"] for call in tk.ttk.Label.call_args_list
            if "textvariable" in call.kwargs
        )
        self.log = tk.Text.return_value
        self.delta.set("-2")
        self.person.set("Jo")

    def search(self, field, value):
        self.field.set(field)
        self.query.set(value)
        self.buttons["Search"]()

    def quantity(self, identifier):
        return self.app.get_product_by("identifier", identifier)[3]

    def log_text(self):
        return "".join(call.args[1] for call in self.log.insert.call_args_list)

    def test_description_update_only_changes_the_displayed_product(self):
        self.search("description", "Widget")
        self.buttons["Update Stock"]()
        self.assertEqual(self.quantity("A1"), 8)
        self.assertEqual(self.quantity("Widget"), 30)
        self.assertEqual(len(self.app.get_logs("Widget")), 1)
        self.assertIn("Qty: 8", self.result.get())

    def test_description_logs_ignore_colliding_identifier(self):
        self.search("description", "Widget")
        self.buttons["Show Logs"]()
        self.assertIn("Sam -> +10", self.log_text())
        self.assertNotIn("Lee", self.log_text())

    def test_changing_updater_keeps_the_displayed_match(self):
        self.search("last_updated_by", "Sam")
        self.assertIn("A1", self.result.get())
        self.app.add_new_product("B2", "Case", 20, "Sam")
        self.buttons["Update Stock"]()
        self.assertIn("A1", self.result.get())
        self.assertIn("Jo", self.result.get())
        self.buttons["Update Stock"]()
        self.assertEqual(self.quantity("A1"), 6)
        self.assertEqual(self.quantity("B2"), 20)
        self.buttons["Show Logs"]()
        self.assertIn("Jo -> -2", self.log_text())

    def test_identifier_actions_work_without_search(self):
        self.query.set(" A1 ")
        self.buttons["Show Logs"]()
        self.assertIn("Sam -> +10", self.log_text())
        self.buttons["Update Stock"]()
        self.assertEqual(self.quantity("A1"), 8)
        self.assertIn("Qty: 8", self.result.get())

    def assert_actions_blocked(self):
        self.buttons["Update Stock"]()
        self.buttons["Show Logs"]()
        self.assertEqual(self.quantity("A1"), 10)
        self.assertEqual(self.quantity("Widget"), 30)
        self.log.insert.assert_not_called()

    def test_editing_query_requires_a_new_search(self):
        self.search("identifier", "A1")
        self.query.set("Widget")
        self.assert_actions_blocked()
        self.buttons["Search"]()
        self.buttons["Update Stock"]()
        self.assertEqual(self.quantity("Widget"), 28)

    def test_switching_field_cannot_redirect_actions(self):
        self.search("description", "Widget")
        self.field.set("identifier")
        self.assert_actions_blocked()

    def test_non_identifier_actions_require_search(self):
        self.field.set("description")
        self.query.set("Widget")
        self.assert_actions_blocked()

    def test_failed_search_cannot_reuse_a_match_or_fall_back_to_an_id(self):
        self.search("description", "Widget")
        self.search("description", "A1")
        self.assert_actions_blocked()

    def test_field_picker_only_offers_supported_fields(self):
        self.assertEqual(self.combo.get("state"), "readonly")
        self.assertEqual(set(self.combo["values"]), {"identifier", "description", "last_updated_by"})

    def test_unsupported_field_is_rejected_even_if_it_is_a_real_column(self):
        with self.assertRaises(ValueError):
            self.app.get_product_by("quantity", "10")
        self.search("quantity", "10")
        self.assertFalse(self.result.get())
        self.assert_actions_blocked()
