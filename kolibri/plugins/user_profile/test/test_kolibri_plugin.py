from django.test import TestCase

from kolibri.plugins.user_profile.kolibri_plugin import UserAuthAsset


class UserProfilePluginDataTestCase(TestCase):
    def test_names_a_language_kolibri_is_not_translated_into(self):
        self.assertIn(
            {"id": "eu", "lang_name": "euskara, euskera"},
            UserAuthAsset().plugin_data["baseLanguageLabels"],
        )
