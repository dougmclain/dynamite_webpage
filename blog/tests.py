import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import BlogPost
from .views import tax_season

TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "blog_images": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
}


class TaxSeasonTests(TestCase):

    def test_december_points_at_next_aprils_return(self):
        self.assertEqual(tax_season(datetime.date(2026, 12, 11)), {"due_year": 2027, "tax_year": 2026})

    def test_season_runs_through_april_15(self):
        self.assertEqual(tax_season(datetime.date(2027, 4, 15)), {"due_year": 2027, "tax_year": 2026})
        self.assertIsNone(tax_season(datetime.date(2027, 4, 16)))

    def test_no_box_in_summer_or_fall(self):
        self.assertIsNone(tax_season(datetime.date(2027, 7, 1)))
        self.assertIsNone(tax_season(datetime.date(2027, 11, 30)))


@override_settings(STORAGES=TEST_STORAGES)
class TaxSeasonBoxOnPostsTests(TestCase):

    def setUp(self):
        author = User.objects.create_user("doug", password="x")
        self.post = BlogPost.objects.create(
            title="Budget ratification", slug="budget-ratification", content="<p>Body</p>",
            author=author, status="published", published_at=timezone.now(),
        )

    def get(self, day):
        with mock.patch("blog.views.timezone.localdate", return_value=day):
            return self.client.get(self.post.get_absolute_url())

    def test_box_links_to_the_tax_page_in_season(self):
        response = self.get(datetime.date(2027, 1, 10))
        self.assertContains(response, "tax-season-box")
        self.assertContains(response, 'href="/hoa-taxes/">See HOA tax return preparation</a>')
        self.assertContains(response, "the 2026 return is due April 15, 2027")

    def test_box_is_hidden_out_of_season(self):
        response = self.get(datetime.date(2027, 6, 1))
        self.assertNotContains(response, "tax-season-box")
