"""„ჩვენ შესახებ“: რატომ შეიქმნა Agent Guard და ვინ ააწყო."""
from dataclasses import dataclass
from urllib.parse import urlsplit

import streamlit as st

from ui.components.frame import frame
from ui.components.icons import icon
from ui.markup import esc, md


@dataclass(frozen=True)
class Member:
    name: str
    linkedin: str = ""
    photo: str = ""  # დამოწმებული საჯარო ფოტო, ატვირთული ლოკალურად ui/static/img/team/


TEAM = (
    Member("ლიზი დეკანოზიშვილი", "https://www.linkedin.com/in/lizidekanozishvili"),
    Member("ლევან ნამიჩეიშვილი", "https://ge.linkedin.com/in/levan-namitcheishvili-884b4125a"),
    Member("ანრი არკანია", "https://ge.linkedin.com/in/anri-arkania-150972296"),
    Member("ოთარ კუხიანიძე", "https://ge.linkedin.com/in/otar-kukhianidze-51b009237"),
)
PRINCIPLES = (
    ("target", "შენ ადგენ პირობებს", "რა გინდა, რამდენს დახარჯავ და რა არის აუცილებელი. მაგალითად, ქურთუკის ზომა და ფერი."),
    ("shield-check", "აგენტი არჩევანს გიმარტივებს", "ადარებს შესაბამის ვარიანტებს, ამოწმებს მნიშვნელოვან დეტალებს და გეუბნება, რისი დადასტურება ვერ შეძლო."),
    ("user-check", "საბოლოო სიტყვა შენია", "სისტემა შეკვეთას შენს დადასტურებულ პირობებთან ამოწმებს. შენი თანხმობის გარეშე გადახდა არ ხდება."),
)


def _member(member: Member) -> str:
    label = esc(member.name)
    initials = esc("".join(word[0] for word in member.name.split()[:2]))
    photo = (f'<img class="ag-team-photo" src="/app/static/img/team/{esc(member.photo)}" alt="" width="96" height="96">'
             if member.photo and member.photo.rsplit(".", 1)[-1] in {"avif", "jpg", "jpeg", "png", "webp"}
             and "/" not in member.photo and "\\" not in member.photo
             else f'<span class="ag-team-initials" aria-hidden="true">{initials}</span>')
    url = urlsplit(member.linkedin)
    linkedin = ""
    if (url.scheme == "https" and url.hostname in {"www.linkedin.com", "ge.linkedin.com", "linkedin.com"}
            and url.netloc == url.hostname and url.path.startswith("/in/") and url.path.removeprefix("/in/").strip("/")):
        linkedin = (f'<a class="ag-team-linkedin" href="{esc(member.linkedin)}" target="_blank" '
                    f'rel="noopener noreferrer" aria-label="{label} · LinkedIn" title="LinkedIn">'
                    '<span aria-hidden="true">in</span></a>')
    return (f'<article class="ag-member"><div class="ag-team-avatar">{photo}</div>'
            f'<h3 class="t">{label}</h3>{linkedin}</article>')

frame(public=True, workspace=False)
with st.container(key="public_about"):
    st.page_link("pages/landing.py", label="მთავარ გვერდზე დაბრუნება", icon=":material/arrow_back:")
    md(
        '<section class="ag-about-hero" aria-labelledby="ag-about-title">'
        '<div class="ag-about-hero-copy"><p class="ag-about-eyebrow">Agent Guard · ჩვენ შესახებ</p>'
        '<h1 id="ag-about-title">აგენტი ეძებს. <span>შენ წყვეტ.</span></h1>'
        '<p class="ag-about-lead">Agent Guard გეხმარება, იპოვო და შეუკვეთო ის, რაც გჭირდება. '
        'ვარიანტების ძებნას აგენტს ანდობ, ყიდვის გადაწყვეტილებას კი შენ იტოვებ.</p>'
        '<div class="ag-about-origin">' + icon("calendar")
        + '<span>შევქმენით GAIA-ს ჰაკათონისთვის · 5–6 დეკემბერი, 2026</span></div></div>'
        '<aside class="ag-about-example" aria-label="შეკვეთის მაგალითი">'
        '<p class="ag-about-example-kicker">ერთი შეკვეთის მაგალითი</p>'
        '<p class="ag-about-example-title">ბავშვის ზამთრის ქურთუკი</p>'
        '<dl><div><dt>ზომა</dt><dd>128</dd></div><div><dt>ფერი</dt><dd>მუქი ლურჯი</dd></div>'
        '<div><dt>ბიუჯეტი, მიტანიანად</dt><dd>250 ₾-მდე</dd></div></dl>'
        '<p class="ag-about-example-status"><span aria-hidden="true"></span> ელოდება შენს არჩევანს</p></aside></section>'
    )
    md(
        '<section class="ag-about-story" aria-labelledby="ag-about-story-title">'
        '<div><p class="ag-about-eyebrow">იდეა</p><h2 id="ag-about-story-title">რატომ ავაშენეთ</h2></div>'
        '<p>ონლაინ ყიდვისას ყველაზე მეტი დრო არჩევანს მიაქვს: ერთი და იგივე ნივთი სხვადასხვა ფასად იყიდება, '
        'მიტანა ცალკე ჯდება და დაბრუნების პირობებიც ყოველთვის ნათელი არ არის. გვინდოდა, აგენტს ეს საქმე '
        'გაემარტივებინა ისე, რომ შენთვის არ გადაეწყვიტა რა გჭირდებოდა ან რამდენი უნდა დაგეხარჯა.</p></section>'
    )
    md(
        '<section aria-label="როგორ მუშაობს Agent Guard" class="ag-about-principles">'
        + "".join(f'<article class="ag-about-principle">{icon(symbol)}<h3>{esc(title)}</h3><p>{esc(copy)}</p></article>'
                  for symbol, title, copy in PRINCIPLES)
        + '</section>'
    )
    md(
        '<section class="ag-team-section" aria-labelledby="ag-team-heading">'
        '<p class="ag-about-eyebrow">პროექტის ავტორები</p><h2 id="ag-team-heading">გუნდი</h2>'
        '<div class="ag-grid team">' + "".join(_member(member) for member in TEAM) + '</div></section>'
    )
