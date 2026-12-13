"""Turns an announcement into what its destinations receive.

The body goes in an embed, but mentions in an embed render without notifying anyone,
so the `@everyone` that actually reaches the community lives in the message content.
Because that notifies everybody, the mentions inside the embed need only read well.

Students are mentioned with a site-native `@{username}` handle rather than a Discord
ID: the same content is served to the frontend, where handles resolve to profiles and
Discord IDs would not. `to_discord` converts the handles into Discord mentions at the
boundary, so the stored content stays Discord-free.

Only the monthly leaderboard has its body generated, and it is generated once and
stored on the announcement so the row stays a record of what was posted.
"""

import re

from django.conf import settings

from ..users.models import User
from ..users.services import Performer
from . import hijri
from .integrations.discord import Embed, Message, mention
from .models import Announcement

MENTION_EVERYONE = "@everyone"

# NOTE: Placeholder Arabic copy, pending the community's own wording.
TITLE = "المتصدرون لشهر {month} {year}"
SUMMARY = "أسماء الفائزين في مسابقة شهر {month} {year}، بارك الله في جهودهم."
BANNER = "🎊 🎊 🎊 🎊 🎊 🎊 🎊"
INTRO = """الحمد لله مُتِمِّ نعمته، والصلاة والسلام على من سار على هديه، انتهينا من شهر {month}."""
WINNERS_HEADING = "## إعلان الفائزين"
WINNERS_LINE = "- المركز {place}: {names} {points} {medal}"
HONOURABLE_HEADING = "**ذكر شرفي**"
HONOURABLE_LINE = "- {names} {points} ✨"

PLACES = {1: "الأول", 2: "الثاني", 3: "الثالث"}
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
VERSES: tuple[str, ...] = (
    # الطغرائي — لامية العجم
    """حُبُّ السَلامَةِ يُثني هَمَّ صاحِبِهِ
عَنِ المَعالي وَيُغري المَرءَ بِالكَسَلِ

فَإِن جَنَحتَ إِلَيهِ فَاِتَّخِذ نَفَقاً
في الأَرضِ أَو سُلَّماً في الجَوِّ فَاِعتَزِلِ""",
    # المتنبي
    """عَلى قَدرِ أَهلِ العَزمِ تَأتي العَزائِمُ
وَتَأتي عَلى قَدرِ الكِرامِ المَكارِمُ

وَتَعظُمُ في عَينِ الصَغيرِ صِغارُها
وَتَصغُرُ في عَينِ العَظيمِ العَظائِمُ""",
    # الإمام الشافعي
    """بِقَدرِ الكَدِّ تُكتَسَبُ المَعالي
وَمَن طَلَبَ العُلا سَهِرَ اللَيالي""",
    # أحمد شوقي
    """وَما نَيلُ المَطالِبِ بِالتَمَنّي
وَلَكِن تُؤخَذُ الدُنيا غِلابا""",
    # المتنبي
    """وَلَم أَرَ في عُيوبِ النّاسِ شَيئاً
كَنَقصِ القادِرينَ عَلى التَمامِ""",
    # المتنبي
    """إِذا غامَرتَ في شَرَفٍ مَرومِ
فَلا تَقنَع بِما دونَ النُجومِ

فَطَعمُ المَوتِ في أَمرٍ حَقيرٍ
كَطَعمِ المَوتِ في أَمرٍ عَظيمِ""",
    # المتنبي
    """وَإِذا كانَتِ النُفوسُ كِباراً
تَعِبَت في مُرادِها الأَجسامُ""",
    # المتنبي
    """ذَريني أَنَل ما لا يُنالُ مِنَ العُلا
فَصَعبُ العُلا في الصَعبِ وَالسَهلُ في السَهلِ

تُريدينَ لُقيانَ المَعالي رَخيصَةً
وَلا بُدَّ دونَ الشَهدِ مِن إِبَرِ النَحلِ""",
    # الإمام الشافعي
    """أَخي لَن تَنالَ العِلمَ إِلّا بِسِتَّةٍ
سَأُنبيكَ عَن تَفصيلِها بِبَيانِ

ذَكاءٌ وَحِرصٌ وَاِجتِهادٌ وَبُلغَةٌ
وَصُحبَةُ أُستاذٍ وَطولُ زَمانِ""",
    # الإمام الشافعي
    """شَكَوتُ إِلى وَكيعٍ سوءَ حِفظي
فَأَرشَدَني إِلى تَركِ المَعاصي

وَأَخبَرَني بِأَنَّ العِلمَ نورٌ
وَنورُ اللَهِ لا يُهدى لِعاصي""",
    # الإمام الشافعي
    """تَعَلَّم فَلَيسَ المَرءُ يولَدُ عالِماً
وَلَيسَ أَخو عِلمٍ كَمَن هُوَ جاهِلُ""",
    # الإمام الشافعي
    """وَمَن لَم يَذُق مُرَّ التَعَلُّمِ ساعَةً
تَجَرَّعَ ذُلَّ الجَهلِ طولَ حَياتِهِ""",
    # الإمام الشافعي
    """سَأَضرِبُ في طولِ البِلادِ وَعَرضِها
أَنالُ مُرادي أَو أَموتُ غَريبا""",
    # الإمام الشاطبي — حرز الأماني
    """وَإِنَّ كِتابَ اللَهِ أَوثَقُ شافِعٍ
وَأَغنى غَناءٍ واهِباً مُتَفَضِّلا

وَخَيرُ جَليسٍ لا يُمَلُّ حَديثُهُ
وَتَردادُهُ يَزدادُ فيهِ تَجَمُّلا""",
    # ابن الوردي — اللامية
    """اُطلُبِ العِلمَ وَلا تَكسَل فَما
أَبعَدَ الخَيرَ عَلى أَهلِ الكَسَل""",
    # أبو فراس الحمداني
    """تَهونُ عَلَينا في المَعالي نُفوسُنا
وَمَن خَطَبَ الحَسناءَ لَم يُغلِها المَهرُ""",
    # أبو العلاء المعري
    """وَإِنّي وَإِن كُنتُ الأَخيرَ زَمانُهُ
لَآتٍ بِما لَم تَستَطِعهُ الأَوائِلُ""",
    # الطغرائي — لامية العجم
    """ودَعْ غمارَ العُلى للمقديمن على
ركوبِها واقتنِعْ منهن بالبَلَلِ

يرضَى الذليلِ بخفضِ العيشِ يخفضُه
والعِزُّ عندَ رسيمِ الأينُقِ الذُلُلِ

فادرأْ بها في نحورِ البِيد جافلةً
معارضاتٍ مثانى اللُّجمِ بالجُدَلِ""",
    # الطغرائي — لامية العجم
    """إن العُلَا حدَّثتِني وهي صادقةٌ
في ما تُحدِّثُ أنَّ العزَّ في النُقَلِ

لو أنَّ في شرفِ المأوى بلوغَ مُنَىً
لم تبرحِ الشمسُ يوماً دارةَ الحَمَلِ""",
    # الطغرائي — لامية العجم
    """أعلِّلُ النفس بالآمالِ أرقُبُها
ما أضيقَ العيشَ لولا فسحةُ الأمَلِ

لم أرتضِ العيشَ والأيامُ مقبلةٌ
فكيف أرضَى وقد ولَّتْ على عَجَلِ""",
    # الطغرائي — لامية العجم
    """غالى بنفسيَ عِرفاني بقيمتِها
فصُنْتُها عن رخيصِ القَدْرِ مبتَذَلِ

وعادةُ النصلِ أن يُزْهَى بجوهرِه
وليس يعملُ إلّا في يدَيْ بَطَلِ""",
    # الطغرائي — لامية العجم
    """وإنّما رجلُ الدُّنيا وواحِدُها
من لا يعوِّلُ في الدُّنيا على رَجُلِ

وحسنُ ظَنِّكَ بالأيام مَعْجَزَةٌ
فظُنَّ شَرّاً وكنْ منها على وَجَلِ""",
    # الطغرائي — لامية العجم
    """غاضَ الوفاءُ وفاضَ الغدرُ وانفرجتْ
مسافةُ الخُلْفِ بين القولِ والعَمَلِ

وشانَ صدقَك عند الناس كِذبُهمُ
وهل يُطابَقُ معوَجٌّ بمعتَدِلِ

إن كان ينجعُ شيءٌ في ثباتِهم
على العُهودِ فسبَقُ السيفِ للعَذَلِ""",
    # الطغرائي — لامية العجم
    """يا وارداً سؤْرَ عيشٍ كلُّه كَدَرٌ
أنفقتَ عُمرَكَ في أيامِكَ الأُوَلِ

فيمَ اعتراضُكَ لُجَّ البحرِ تركَبُهُ
وأنتَ تكفيك منه مصّةُ الوَشَلِ

مُلْكُ القناعةِ لا يُخْشَى عليه ولا
يُحتاجُ فيه إِلى الأنصار والخَوَلِ""",
    # الطغرائي — لامية العجم
    """ترجو البَقاءَ بدارِ لا ثَباتَ لها
فهل سَمِعْتَ بظلٍّ غيرِ منتقلِ

ويا خبيراً على الأسرار مُطّلِعاً
اصْمُتْ ففي الصَّمْتِ مَنْجاةٌ من الزَّلَلِ""",
    # الطغرائي — لامية العجم
    """قد رشَّحوك لأمرٍ إنْ فطِنتَ لهُ
فاربأْ بنفسكَ أن ترعى مع الهَمَلِ""",
)


def verse_for_month(hijri_year: int, hijri_month: int) -> str:
    """The verse that opens a month's leaderboard.

    Picked from the month rather than at random: the announcement can be regenerated
    and a rerun edits the message already in Discord, so the same month has to keep
    producing the same verse.
    """

    return VERSES[(hijri_year * 12 + hijri_month) % len(VERSES)]


def top_performers_title(hijri_year: int, hijri_month: int) -> str:
    return TITLE.format(
        month=hijri.month_name(hijri_year, hijri_month), year=hijri_year
    )


def top_performers_summary(hijri_year: int, hijri_month: int) -> str:
    return SUMMARY.format(
        month=hijri.month_name(hijri_year, hijri_month), year=hijri_year
    )


def _points(points: int) -> str:
    """Arabic number agreement: نقطتان for two, نقاط for three to ten, نقطة beyond."""

    if points == 1:
        return "بنقطة واحدة"
    if points == 2:
        return "بنقطتين"
    return f"ب{points} {'نقاط' if points <= 10 else 'نقطة'}"


def _names(performers: list[Performer]) -> str:
    """Students sharing a rank are listed together on one line."""

    return " و ".join(f"@{performer.user.username}" for performer in performers)


def _ranked(performers: list[Performer]) -> dict[int, list[Performer]]:
    groups: dict[int, list[Performer]] = {}
    for performer in performers:
        groups.setdefault(performer.rank, []).append(performer)
    return groups


def top_performers_content(
    performers: list[Performer],
    hijri_year: int,
    hijri_month: int,
) -> str:
    """Render the leaderboard body: a verse, the month's greeting, then the ranking."""

    groups = _ranked(performers)
    winning = settings.ANNOUNCEMENTS_WINNING_RANKS
    winners = {rank: students for rank, students in groups.items() if rank <= winning}
    honourable = {rank: students for rank, students in groups.items() if rank > winning}

    blocks = [
        BANNER,
        verse_for_month(hijri_year, hijri_month),
        BANNER,
        INTRO.format(month=hijri.month_name(hijri_year, hijri_month)),
    ]

    if winners:
        blocks.append(
            "\n".join(
                [WINNERS_HEADING]
                + [
                    WINNERS_LINE.format(
                        place=PLACES[rank],
                        names=_names(winners[rank]),
                        points=_points(winners[rank][0].points),
                        medal=MEDALS[rank],
                    )
                    for rank in sorted(winners)
                ]
            )
        )

    if honourable:
        blocks.append(
            "\n".join(
                [HONOURABLE_HEADING]
                + [
                    HONOURABLE_LINE.format(
                        names=_names(honourable[rank]),
                        points=_points(honourable[rank][0].points),
                    )
                    for rank in sorted(honourable)
                ]
            )
        )

    return "\n\n".join(blocks)


def announcement_embed(announcement: Announcement) -> Embed:
    return Embed(title=announcement.title, description=announcement.content)


def announcement_message(announcement: Announcement) -> Message:
    """Ping in the content, body in the embed — an embed on its own notifies nobody."""

    return Message(
        content=MENTION_EVERYONE,
        embed=announcement_embed(announcement),
    )


# Matches users.models.UsernameValidator; not after a word character, so emails are skipped.
HANDLE = re.compile(r"(?<!\w)@([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)")


def discord_announcement_message(announcement: Announcement) -> Message:
    """`announcement_message` adapted for Discord: handles become Discord mentions."""

    message = announcement_message(announcement)
    message["embed"]["description"] = to_discord(message["embed"]["description"])
    return message


def _discord_names(usernames: set[str]) -> dict[str, str]:
    """Map each `@{username}` handle to its Discord form.

    A linked student becomes a Discord mention; an unlinked one becomes their display
    name, since `@username` reads as Discord markup there and means nothing.
    """

    users = User.objects.in_bulk(usernames, field_name="username")
    return {
        username: mention(
            users[username].discord_id,
            f"{users[username].first_name} {users[username].last_name}",
        )
        if username in users
        else f"@{username}"
        for username in usernames
    }


def to_discord(text: str) -> str:
    """Swap `@{username}` handles for Discord mentions ahead of sending."""

    handles = set(HANDLE.findall(text))
    if not handles:
        return text
    names = _discord_names(handles)
    return HANDLE.sub(lambda match: names[match[1]], text)
