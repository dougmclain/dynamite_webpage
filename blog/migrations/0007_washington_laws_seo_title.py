"""Data migration: new search title for the Washington HOA laws guide.

Search Console, Dec 19-25 2026: the guide was shown 1,094 times at an average
position of 7.5 and got 1 click. The old title, "Washington HOA Laws 2026: The
Complete WUCIOA Guide", leads with an acronym most owners don't know and a year
about to go stale. The new one uses the statute number people search for.

Only seo_title changes, so the on-page headline and URL stay the same. Safe to
re-run; the reverse is a no-op.
"""
from django.db import migrations

SLUG = "washington-hoa-laws-wucioa-guide"
SEO_TITLE = "Washington HOA Laws Explained: RCW 64.90 Guide for Boards"


def forwards(apps, schema_editor):
    BlogPost = apps.get_model("blog", "BlogPost")
    BlogPost.objects.filter(slug=SLUG).update(seo_title=SEO_TITLE)


class Migration(migrations.Migration):

    dependencies = [("blog", "0006_redfin_feature_post")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
