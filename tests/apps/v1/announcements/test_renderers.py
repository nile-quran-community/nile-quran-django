import datetime as dt

import pytest

from nile_quran_community_api.apps.v1.announcements import renderers
from nile_quran_community_api.apps.v1.announcements.integrations import discord
from nile_quran_community_api.apps.v1.announcements.models import Announcement
from nile_quran_community_api.apps.v1.users.services import Performer

IN_SHAABAN = dt.date(2026, 2, 1)
SHAABAN = (1447, 8)


@pytest.fixture
def performer(make_student):
    def _make(username, points, rank):
        student = make_student(username, points, IN_SHAABAN)
        return Performer(user=student, points=points, rank=rank)

    return _make


@pytest.mark.django_db
class TestTopPerformersContent:
    def test_opens_with_a_banner_and_a_verse(self, performer):
        content = renderers.top_performers_content([performer("a", 5, 1)], *SHAABAN)

        assert content.startswith(renderers.BANNER)
        assert renderers.verse_for_month(*SHAABAN) in content

    def test_greets_the_month_that_ended(self, performer):
        content = renderers.top_performers_content([performer("a", 5, 1)], *SHAABAN)

        assert "انتهينا من شهر شعبان" in content

    def test_lists_winners_from_first_place_down(self, performer):
        performers = [
            performer("first", 12, 1),
            performer("second", 10, 2),
            performer("third", 9, 3),
        ]

        content = renderers.top_performers_content(performers, *SHAABAN)

        places = [line for line in content.splitlines() if line.startswith("- المركز")]
        assert [p.split(":")[0] for p in places] == [
            "- المركز الأول",
            "- المركز الثاني",
            "- المركز الثالث",
        ]

    def test_lists_ranks_beyond_the_third_as_honourable_mentions(self, performer):
        performers = [
            performer("first", 12, 1),
            performer("second", 10, 2),
            performer("third", 9, 3),
            performer("fourth", 7, 4),
            performer("fifth", 6, 5),
        ]

        content = renderers.top_performers_content(performers, *SHAABAN)

        assert renderers.HONOURABLE_HEADING in content
        honourable = content.split(renderers.HONOURABLE_HEADING)[1]
        assert "ب7 نقاط" in honourable
        assert "ب6 نقاط" in honourable
        assert "المركز" not in honourable

    def test_winning_rank_count_comes_from_settings(self, performer, settings):
        settings.ANNOUNCEMENTS_WINNING_RANKS = 1
        performers = [performer("first", 12, 1), performer("second", 10, 2)]

        content = renderers.top_performers_content(performers, *SHAABAN)

        winners, honourable = content.split(renderers.HONOURABLE_HEADING)
        assert "المركز الأول" in winners
        assert "المركز الثاني" not in winners
        assert "ب10 نقاط" in honourable

    def test_omits_the_honourable_section_when_nobody_qualifies(self, performer):
        content = renderers.top_performers_content([performer("a", 5, 1)], *SHAABAN)

        assert renderers.HONOURABLE_HEADING not in content

    def test_students_sharing_a_rank_share_a_line(self, performer):
        performers = [performer("one", 12, 1), performer("two", 12, 1)]

        content = renderers.top_performers_content(performers, *SHAABAN)

        first = [li for li in content.splitlines() if li.startswith("- المركز الأول")]
        assert len(first) == 1
        assert " و " in first[0]
        assert first[0].count("ب12 نقطة") == 1

    def test_mentions_students_by_their_username(self, performer):
        content = renderers.top_performers_content(
            [performer("winner", 5, 1)], *SHAABAN
        )

        assert "@winner" in content
        assert "<@" not in content

    def test_title_carries_the_hijri_month_and_year(self):
        assert renderers.top_performers_title(*SHAABAN) == "المتصدرون لشهر شعبان 1447"


class TestArabicPointAgreement:
    @pytest.mark.parametrize(
        ("points", "expected"),
        [
            (1, "بنقطة واحدة"),
            (2, "بنقطتين"),
            (3, "ب3 نقاط"),
            (9, "ب9 نقاط"),
            (10, "ب10 نقاط"),
            (11, "ب11 نقطة"),
            (12, "ب12 نقطة"),
        ],
    )
    def test_unit_agrees_with_the_number(self, points, expected):
        assert renderers._points(points) == expected


class TestPoetry:
    def test_the_same_month_always_gets_the_same_verse(self):
        """A rerun edits the posted message, so the verse must not drift."""

        assert renderers.verse_for_month(*SHAABAN) == renderers.verse_for_month(
            *SHAABAN
        )

    def test_consecutive_months_differ(self):
        assert renderers.verse_for_month(1447, 8) != renderers.verse_for_month(1447, 9)


@pytest.mark.django_db
class TestToDiscord:
    def test_converts_a_linked_students_handle_to_a_discord_mention(self, make_student):
        make_student("linked", 0, IN_SHAABAN, discord_id="99")

        assert renderers.to_discord("المركز الأول: @linked") == "المركز الأول: <@99>"

    def test_converts_every_handle_in_one_lookup(
        self, make_student, django_assert_num_queries
    ):
        make_student("one", 0, IN_SHAABAN, discord_id="1")
        make_student("two", 0, IN_SHAABAN, discord_id="2")

        with django_assert_num_queries(1):
            assert renderers.to_discord("@one و @two") == "<@1> و <@2>"

    def test_an_unlinked_student_is_mentioned_by_name(self, make_student):
        make_student("unlinked", 0, IN_SHAABAN)

        assert renderers.to_discord("@unlinked") == "طالب unlinked"

    def test_a_username_with_dots_and_dashes_is_one_handle(self, make_student):
        make_student("omar.k-1", 0, IN_SHAABAN, discord_id="7")

        assert renderers.to_discord("@omar.k-1 و @omar.k-1.") == "<@7> و <@7>."

    def test_an_email_address_is_not_a_handle(self, make_student):
        make_student("example", 0, IN_SHAABAN, discord_id="5")

        assert renderers.to_discord("team@example.com") == "team@example.com"

    def test_an_unknown_handle_is_left_alone(self):
        assert renderers.to_discord("@ghost") == "@ghost"

    def test_text_without_handles_is_untouched_and_queries_nothing(
        self, django_assert_num_queries
    ):
        with django_assert_num_queries(0):
            assert renderers.to_discord("لا طلاب هنا") == "لا طلاب هنا"


@pytest.mark.django_db
class TestAnnouncementMessage:
    def test_pings_in_content_and_body_in_the_embed(self):
        announcement = Announcement(title="عنوان", content="محتوى")

        assert renderers.announcement_message(announcement) == {
            "content": "@everyone",
            "embed": {"title": "عنوان", "description": "محتوى"},
        }

    def test_embed_payload_converts_for_discord(self):
        embed = discord._embed({"title": "عنوان", "description": "محتوى"})

        assert (embed.title, embed.description) == ("عنوان", "محتوى")
