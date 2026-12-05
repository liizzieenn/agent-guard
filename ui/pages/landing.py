"""საჯარო მთავარი გვერდი: Agent Guard-ის შინაარსი და ინტერაქტიული, სიმულირებული დემო."""
from dataclasses import dataclass

import streamlit as st

from ui.components.frame import frame
from ui.components.header import home_link
from ui.components.icons import icon
from ui.markup import esc, md
from ui.state import current_user

LOGIN_PAGE = "pages/login.py"
AGENT_PAGE = "pages/agent.py"


@dataclass(frozen=True)
class DemoScenario:
    label: str
    status: str
    messages: tuple[tuple[str, str, str], ...]


DEMO_SCENARIOS: dict[str, DemoScenario] = {
    "coffee": DemoScenario("ყავა", "მეხსიერება", (
        ("user", "პირველი შეკვეთა", "ჩემი სტანდარტული ყავა დაიმახსოვრე: არაბიკა, 250 გ, მაქს. 20₾."),
        ("assistant", "AI აგენტი", "დავიმახსოვრე როგორც შენი სტანდარტული არჩევანი."),
        ("user", "შემდეგი შეკვეთა", "ჩემი ჩვეულებრივი ყავა მინდა."),
        ("assistant", "AI აგენტი", "მახსოვს: არაბიკა, 250 გ, მაქს. 20₾. ძებნას ჯერ არ ვიწყებ."),
        ("intent", "ერთი დასტური ძებნამდე",
         "არაბიკა, 250 გ · მაქს. 20₾ · ნინო ბერიძე · 599 00 00 00 · თბილისი, რუსთაველის გამზირი 12."),
        ("user", "თქვენ", "ვადასტურებ ამ მიზანს."),
        ("offer", "შედარება", "ახლა ვადარებ საბოლოო ფასს, მიტანასა და აქციებს — დამატებითი ზოგადი დასტურის გარეშე."),
    )),
    "clothing": DemoScenario("ქურთუკი", "ინტეგრირებული მაგალითი", (
        ("user", "თქვენ", "ბავშვისთვის ქურთუკი მინდა, ზომა 128."),
        ("assistant", "AI აგენტი", "რა ბიუჯეტით? მიტანისთვის მომწერეთ სახელი, გვარი, ნომერი და მისამართი."),
        ("user", "თქვენ", "250₾-მდე · ნინო ბერიძე · 599 00 00 00 · თბილისი, რუსთაველის გამზირი 12."),
        ("intent", "ერთი დასტური ძებნამდე",
         "ქურთუკი, ზომა 128 · მაქსიმუმ 250₾ · ნინო ბერიძე · 599 00 00 00 · თბილისი, რუსთაველის გამზირი 12."),
        ("user", "თქვენ", "ამ მიზანს ვადასტურებ."),
        ("assistant", "AI აგენტი", "ვადარებ ფასს, მიტანასა და შეფასებებს; ოფიციალურ აქციებსაც ვამოწმებ."),
        ("offer", "შედარება", "ქურთუკი 239₾. ნაკრების აქცია სხვა ნივთს ამატებს — მას თქვენი ცალკე არჩევანის გარეშე არ დავამატებ."),
    )),
    "subscription": DemoScenario("გამოწერები", "შენახული გეგმა", (
        ("user", "თქვენ", "ყავის ყოველთვიური მიწოდება და მიტანის წევრობა მაინტერესებს."),
        ("assistant", "AI აგენტი", "ეს ორი გეგმაა: პროდუქტის პერიოდული მიწოდება და მაღაზიის წევრობა. "
                                    "მაღაზიაში ვერც გავააქტიურებ და თანხას ვერ ჩამოგაჭრით."),
        ("user", "თქვენ", "ჩაიწერე: ყავა 20₾ თვეში, წევრობა 9.99₾ თვეში; ჯერ მხოლოდ ჩანაწერი."),
        ("assistant", "AI აგენტი", "ორივე გეგმას Agent Guard-ში შევინახავ — ეს არ ჩართავს მიწოდებას ან უფასო მიტანას."),
        ("user", "თქვენ", "კი, შეინახე."),
        ("offer", "შენახული ჩანაწერი", "გეგმები შენახულია. მაღაზიაში არც გამოწერა გააქტიურებულა და არც თანხა ჩამოგჭრიათ."),
    )),
}


def _landing_demo() -> None:
    playing = st.session_state.get("landing_demo_playing", True)
    if not isinstance(playing, bool):
        playing = True
    run = st.session_state.get("landing_demo_run", 0)
    if not isinstance(run, int) or run < 0:
        run = 0
    scenario_id = st.session_state.get("landing_demo_scenario", "coffee")
    if not isinstance(scenario_id, str) or scenario_id not in DEMO_SCENARIOS:
        scenario_id = "coffee"
    scenario = DEMO_SCENARIOS[scenario_id]

    md('<div id="try-demo"></div>')
    with st.container(key=f"landing_demo_{run}"):
        choices = st.columns(len(DEMO_SCENARIOS))
        for col, (key, option) in zip(choices, DEMO_SCENARIOS.items()):
            if col.button(option.label, key=f"landing_scenario_{key}",
                          type="primary" if key == scenario_id else "secondary", width="stretch"):
                st.session_state["landing_demo_scenario"] = key
                st.session_state["landing_demo_playing"] = True
                st.session_state["landing_demo_run"] = run + 1
                st.rerun()

        paused = "" if playing else " is-paused"
        messages = []
        for index, (kind, speaker, content) in enumerate(scenario.messages, 1):
            messages.append(
                f'<div class="ag-demo-line ag-demo-line--{index} ag-demo-kind--{kind}">'
                f'<span class="ag-demo-speaker">{esc(speaker)}</span>'
                f'<div class="ag-demo-bubble">{esc(content)}</div></div>'
            )
        md(f'<div class="ag-landing-demo{paused}">'
           '<div class="ag-landing-demo-head"><b>AI გიმახსოვრებს შენს მითითებებს</b>'
           f'<span class="ag-landing-demo-status">{esc(scenario.status)}</span></div>'
           '<div class="ag-demo-conversation">' + "".join(messages) + "</div></div>")
        controls = st.columns(2)
        if controls[0].button("შეჩერება" if playing else "გაგრძელება",
                              key="landing_demo_toggle", width="stretch"):
            st.session_state["landing_demo_playing"] = not playing
            st.rerun()
        if controls[1].button("თავიდან", key="landing_demo_replay", width="stretch"):
            st.session_state["landing_demo_playing"] = True
            st.session_state["landing_demo_run"] = run + 1
            st.rerun()
    st.caption(
        "დემო საუბრია სიმულირებული. შესული მომხმარებლის პროდუქტის პრეფერენციები აგენტს შეუძლია დაიმახსოვროს. "
        "სცენარში მითითებული ფასები მომხმარებლის მაგალითია და არა მაღაზიის შეთავაზება. გამოწერის გეგმები მხოლოდ "
        "Agent Guard-ში ინახება — მაღაზიაში არ აქტიურდება და თანხას არ ჩამოჭრის. "
        "დაბრუნების პირობას აგენტი მხოლოდ მაღაზიის მონაცემის არსებობისას ადასტურებს; ინვოისის ჩამოტვირთვა "
        "მხოლოდ დაკავშირებული ანგარიშით „ყველაფერი“ მაღაზიაზეა მხარდაჭერილი."
    )


def _header() -> None:
    with st.container(key="landing_nav"):
        brand, security, about, try_col, login_col = st.columns([2.4, 1.3, 1.4, 1, 1.2])
        with brand:
            home_link()
        with security:
            st.page_link("pages/security.py", label="უსაფრთხოება")
        with about:
            st.page_link("pages/about.py", label="ჩვენ შესახებ")
        with try_col:
            md('<a class="ag-landing-try" href="#try-demo">სცადე</a>')
        with login_col:
            st.page_link(LOGIN_PAGE, label="შესვლა")


def _how_it_works() -> None:
    md('<section class="ag-landing-how"><div class="ag-landing-eyebrow">უსაფრთხო AI შეძენა</div>'
       '<h2>შენ აკონტროლებ წესებს. აგენტი ასრულებს საქმეს.</h2>'
       '<div class="ag-landing-steps">'
       '<article><span>01</span><h3>მიუთითე მიზანი</h3><p>პროდუქტი, ბიუჯეტი, მიმღები და მიტანის დეტალები.</p></article>'
       '<article><span>02</span><h3>დაადასტურე წინასწარ</h3><p>ერთი მკაფიო მანდატი ძებნის დაწყებამდე.</p></article>'
       '<article><span>03</span><h3>შეადარე და იყიდე</h3><p>ფასი, მიწოდება და დადასტურებული აქციები — მანდატის ფარგლებში.</p></article>'
       "</div></section>")


frame(public=True)
if current_user() is not None:
    st.switch_page(AGENT_PAGE)

_header()
with st.container(key="landing_hero"):
    intro, demo = st.columns([1, 1.15], gap="large")
    with intro:
        md('<div class="ag-landing-hero-copy"><div class="ag-landing-eyebrow">Agent Guard · უსაფრთხო agentic commerce</div>'
           '<h1>AI ყიდულობს შენს წესებში.</h1>'
           '<p>შენ უთითებ რას ეძებ, რამდენის დახარჯვა შეიძლება და სად უნდა მიიტანონ. '
           'აგენტი ჯერ გაჩვენებს შესათანხმებელ მიზანს, შემდეგ კი უსაფრთხოდ ეძებს და ადარებს.</p>'
           '<div class="ag-landing-points">'
           '<span>' + icon("lock") + "ბიუჯეტის ზღვარი</span>"
           '<span>' + icon("shield-check") + "Firewall-ის შემოწმება</span>"
           '<span>' + icon("badge-check") + "ხელმოწერილი მანდატი</span>"
           "</div></div>")
    with demo:
        _landing_demo()

_how_it_works()
