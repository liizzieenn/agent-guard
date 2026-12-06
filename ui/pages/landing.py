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
    "coffee": DemoScenario("დილის ყავა", "შენახული გეგმა", (
        ("user", "შენ", "ჩქარაში კაპუჩინო მომიძებნე. ვაკეში მიტანა რამდენ ხანს დასჭირდება?"),
        ("offer", "მაღაზიის პასუხი", "აგენტი ჩქარას კატალოგში ეძებს კაპუჩინოს და გაჩვენებს მიტანის სავარაუდო დროს, თუ მაღაზია აბრუნებს."),
        ("user", "შენ", "შეინახე გეგმა: ერთი კაპუჩინო ყოველ დილით, 09:00-ზე."),
        ("assistant", "Agent Guard", "გეგმა შენახულია. დილის 9-ზე შეკვეთა ავტომატურად არ გაიგზავნება და თანხა არ ჩამოიჭრება."),
        ("intent", "დღევანდელი შეკვეთა", "ერთი საცდელი შეკვეთისთვის გადაამოწმე მისამართი, მიტანის ფასი და სრული ჯამი, შემდეგ დაადასტურე."),
    )),
    "refund": DemoScenario("რეფანდი", "სატესტო ბარათი", (
        ("user", "შენ", "„ყველაფერში“ გადახდილი შეკვეთის თანხა დამიბრუნე."),
        ("assistant", "Agent Guard", "გახსენი იმ შეკვეთის ქვითარი და აირჩიე „თანხის დაბრუნების მოთხოვნა“."),
        ("intent", "რას ამოწმებს მაღაზია", "გაგზავნამდე დასაშვებ შეკვეთაზე შეიძლება თანხა სრულად დაბრუნდეს. ჩაბარებულ შეკვეთაზე გადაწყვეტილებას მაღაზია იღებს."),
        ("offer", "რეფანდის სტატუსი", "მოთხოვნა ჯერ დაბრუნებას არ ნიშნავს. ჩაბარებულ შეკვეთაზე დამტკიცების შემდეგ დასაშვები ნივთის თანხა ბრუნდება, მიტანის საფასური კი არა."),
    )),
    "solana": DemoScenario("Solana Devnet", "სატესტო ქსელი", (
        ("user", "შენ", "ამ შეკვეთაზე Solana Devnet-ით გადახდა მინდა."),
        ("assistant", "Agent Guard", "თუ შეკვეთა ამ მეთოდს უჭერს მხარს, გამოიყენე მიბმული Devnet საფულე. რეალური თანხა არ იხარჯება."),
        ("intent", "გადახდის შემოწმება", "თუ საცდელი ბალანსი საკომისიოს ჩათვლით არ კმარა, გადახდა ვერ გაგრძელდება."),
        ("offer", "გადახდის სტატუსი", "შეკვეთა გადახდილად მხოლოდ მას შემდეგ ინიშნება, რაც მაღაზია Devnet ტრანზაქციას გადაამოწმებს."),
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
           '<div class="ag-landing-demo-head"><b>მაგალითი</b>'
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
    md(
        '<details class="ag-demo-disclosure"><summary>რა არის რეალური და რა არის სატესტო?</summary><p>'
        "აქ ნაჩვენები დიალოგები საილუსტრაციოა. აგენტში საუბარი, მაღაზიის კატალოგში ძებნა და Firewall-ის "
        "შემოწმება რეალურად მუშაობს. ბარათი, Solana Devnet და თანხის დაბრუნება სატესტოა. "
        "დილის ყავის გეგმა ინახება, მაგრამ ავტომატურ შეკვეთას არ რთავს.</p></details>"
    )


def _btn(label: str, href: str, outline: bool = False, small: bool = False) -> str:
    """Axonix-ის ღილაკი („rolling" წარწერით) HTML ბმულისთვის. სტილი: styles/base.css (.ag-btn)."""
    cls = "ag-btn" + (" outline" if outline else "") + (" sm" if small else "")
    return (f'<a class="{cls}" href="{esc(href)}" target="_self">'
            f'<span class="roll" data-t="{esc(label)}">{esc(label)}</span></a>')


def _tag(text: str, icon_name: str = "shield-check") -> str:
    return f'<span class="ag-tag"><span class="chip">{icon(icon_name)}</span>{esc(text)}</span>'


def _demo_path() -> str:
    return "agent" if current_user() is not None else "login"


def _header() -> None:
    with st.container(key="landing_nav"):
        brand, security, about, dev, try_col, login_col = st.columns([2.4, 1.25, 1.25, 1.6, 1, 1.1],
                                                                vertical_alignment="center")
        with brand:
            home_link()
        with security:
            st.page_link("pages/security.py", label="უსაფრთხოება")
        with about:
            st.page_link("pages/about.py", label="ჩვენ შესახებ")
        with dev:
            st.page_link("pages/developers.py", label="დეველოპერებისთვის")
        with try_col:
            md(f'<a class="ag-landing-try" href="{_demo_path()}" target="_self">სცადე დემო</a>')
        with login_col:
            if current_user() is None:
                st.page_link(LOGIN_PAGE, label="შესვლა")
            else:
                st.page_link(AGENT_PAGE, label="აგენტი")


def _hero() -> None:
    """Axonix-ის hero: ტალღების ფონი, ტეგი, დიდი სათაური, ორი ღილაკი და ხელების ფოტო ქვემოთ."""
    md('<section class="ag-lp-hero"><div class="ag-lp-hero-inner">'
       + _tag("Agent Guard · უსაფრთხო შოპინგი")
       + '<h1>შენ ადგენ წესებს. აგენტი ყიდულობს.</h1>'
       '<p>მიუთითე, რას ეძებ, რა ბიუჯეტი გაქვს და სად გინდა მიტანა. '
       'აგენტი ძებნას მხოლოდ შენი დასტურის შემდეგ იწყებს.</p>'
       '<div class="ag-lp-actions">' + _btn("სცადე დემო", _demo_path())
       + _btn("როგორ მუშაობს", "#how-it-works", outline=True)
       + '</div></div>'
       '<div class="ag-lp-hands"><img src="/app/static/img/hero-hands.png" alt="რობოტის და ადამიანის ხელები">'
       '<span class="ag-hand ag-hand--robot" aria-hidden="true"></span>'
       '<span class="ag-hand ag-hand--human" aria-hidden="true"></span>'
       '</div></section>')
    st.html("""<script>
(() => {
  if (CSS.supports('animation-timeline: scroll(nearest block)') && CSS.supports('animation-range: 18px 165px')) return;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let pending = false;
  function draw() {
    pending = false;
    const stage = document.querySelector('.ag-lp-hands');
    if (!stage || motion.matches) return;
    const main = stage.closest('[data-testid="stMain"]');
    const viewport = main && main.scrollHeight > main.clientHeight ? main : document.scrollingElement;
    const p = Math.max(0, Math.min(1, ((viewport?.scrollTop || 0) - 18) / 147));
    const ease = p * p * (3 - 2 * p);
    stage.style.setProperty('--ag-touch-progress', ease);
    stage.dataset.agMotion = p >= .985 ? 'touch' : 'scroll';
  }
  function refresh() {
    if (!pending) { pending = true; requestAnimationFrame(draw); }
  }
  if (!window.__agHeroScroll) {
    window.__agHeroScroll = refresh;
    document.addEventListener('scroll', refresh, {capture: true, passive: true});
    window.addEventListener('resize', refresh, {passive: true});
    motion.addEventListener('change', refresh);
  }
  window.__agHeroScroll();
})();
</script>""", unsafe_allow_javascript=True)


TICKER = (("lock", "ბიუჯეტის ზღვარი"), ("shield-check", "Firewall-ის შემოწმება"),
          ("badge-check", "ხელმოწერილი მანდატი"), ("user-check", "შენი დასტური ძებნამდე"),
          ("eye-off", "პაროლი ღია სახით არ ინახება"))


def _ticker() -> None:
    items = "".join(f'<span>{icon(name)}{esc(text)}</span>' for name, text in TICKER)
    md(f'<div class="ag-lp-ticker"><div class="ag-lp-track">{items}{items}</div></div>')


STEPS = (
    ("უთხარი, რა გინდა", "აგენტს ქართულად ელაპარაკები. ის დაკავშირებული მაღაზიის კატალოგში ეძებს და პასუხს მის მონაცემებზე აყრდნობს.",
     "კაპუჩინო ვაკეში · ერთი ჭიქა"),
    ("შეამოწმე შეკვეთის ჯამი", "მანდატში შენ ადგენ ყიდვის პირობებს. თუ ჯამი ლიმიტს აჭარბებს, Firewall გადახდას აჩერებს.",
     "ნივთის ფასი + მიტანა"),
    ("ნახე, რა ხდება შემდეგ", "დადასტურებულ სატესტო გადახდაზე ჩნდება ქვითარი. რეფანდის მოთხოვნა და თანხის დაბრუნება ცალკე სტატუსებია.",
     "ქვითარი · რეფანდი"),
)


def _how_it_works() -> None:
    """Show the purchase flow beside illustrative, selectable conversations."""
    md('<div id="how-it-works"></div>')
    with st.container(key="landing_how"):
        steps, demo = st.columns([1, 1.05], gap="large")
        with steps:
            md('<section class="ag-landing-how">' + _tag("მაგალითები", "tag")
               + '<h2>როგორ მუშაობს</h2>'
               '<p class="ag-lp-sub">ნახე, როგორ ინახება დილის ყავის გეგმა, როგორ მოითხოვ რეფანდს და '
               'როგორ დასტურდება Solana Devnet-ის გადახდა.</p><div class="ag-landing-steps">'
               + "".join(f'<article><span class="ag-step-index" aria-hidden="true">0{i}</span>'
                         f'<div><h3>{esc(t)}</h3><p>{esc(d)}</p><small>{esc(example)}</small></div></article>'
                         for i, (t, d, example) in enumerate(STEPS, 1))
               + '</div></section>')
        with demo:
            _landing_demo()


FEATURES = (
    ("why-icon-1.svg", "ბიუჯეტის ზღვარი", "აგენტი ვერ გადახდის იმაზე მეტს, ვიდრე მანდატში დაადასტურე."),
    ("why-icon-2.svg", "Firewall-ის შემოწმება", "ყოველი კალათა და გადახდა მოწმდება მანდატთან; შეუსაბამობისას "
                                               "გადახდა ჩერდება და შენ გეკითხება."),
    ("why-icon-3.svg", "ხელმოწერილი მანდატი", "დადასტურებული მიზანი ხელმოწერილია: მოგვიანებითაც შეგიძლია "
                                             "შეამოწმო, რა დაუშვი."),
)


def _features() -> None:
    md('<section class="ag-lp-features"><div class="ag-lp-head">' + _tag("როგორ გიცავს", "shield")
       + '<h2>უსაფრთხოება ყოველ ნაბიჯზე</h2></div><div class="ag-lp-grid">'
       + "".join(f'<article><span class="ag-lp-ico"><img src="/app/static/img/{img}" alt=""></span>'
                 f'<h3>{esc(t)}</h3><p>{esc(d)}</p></article>' for img, t, d in FEATURES)
       + '</div></section>')


FAQ = (
    ("რა არის მანდატი?", "ერთი დადასტურებული მიზანი: რას ყიდულობ, მაქსიმუმ რამდენად, ვისთვის და სად უნდა მიიტანონ. "
                         "აგენტი მხოლოდ მის ფარგლებში მოქმედებს."),
    ("შეუძლია აგენტს მანდატს გადააჭარბოს?", "არა. ყოველ კალათასა და გადახდას დამოუკიდებელი Firewall ადარებს "
                                             "მანდატს; შეუსაბამობისას გადახდა ჩერდება და გადაწყვეტილებას შენ იღებ."),
    ("სად ინახება ჩემი მონაცემები?", "შენს ანგარიშზე. „ანგარიშის“ გვერდზე შეგიძლია ყველაფერი ჩამოტვირთო ან წაშალო; "
                                     "პაროლი ღია სახით არსად ინახება."),
)


def _faq() -> None:
    items = "".join(f'<details{" open" if i == 0 else ""}><summary>{esc(q)}<span class="chev"></span></summary>'
                    f'<p>{esc(a)}</p></details>' for i, (q, a) in enumerate(FAQ))
    md('<section class="ag-lp-faq"><div class="ag-lp-faq-left">' + _tag("ხშირი კითხვები", "alert")
       + '<h2>კითხვები და პასუხები</h2><p class="ag-lp-sub">ის, რაც ყველაზე ხშირად გვეკითხებიან '
       'Agent Guard-ზე.</p>' + _btn("სცადე დემო", _demo_path()) + '</div>'
       f'<div class="ag-lp-faq-list">{items}</div></section>')


def _cta_and_footer() -> None:
    signed_in = current_user() is not None
    account_link = "გახსენი აგენტი" if signed_in else "შესვლა"
    account_path = "agent" if signed_in else "login"
    account_intro = ("გადადით აგენტზე და განსაზღვრეთ, რისი ყიდვა შეუძლია მას." if signed_in
                     else "შექმენი ანგარიში და განსაზღვრე, რისი ყიდვა შეუძლია აგენტს.")
    md('<section class="ag-lp-cta"><div>' + _tag("დაიწყე ახლა", "user-check")
       + '<h2>შენი პირველი მანდატი</h2>'
       f'<p class="ag-lp-sub">{account_intro}</p></div>'
       + _btn(account_link if signed_in else "შესვლა ან რეგისტრაცია", account_path) + '</section>'
       '<footer class="ag-lp-footer"><div class="ag-lp-footer-bg"><img class="cube" src="/app/static/img/cube.png" alt=""></div>'
       '<div class="ag-lp-footer-top"><div><a class="ag-lp-brand" href="#" target="_self">Agent Guard</a>'
       '<p>სავაჭრო აგენტი, რომელიც შენს მიერ დადასტურებულ წესებს მიჰყვება.</p></div>'
       '<div class="ag-lp-cols"><div><b>ბმულები</b><a href="security" target="_self">უსაფრთხოება</a>'
       '<a href="about" target="_self">ჩვენ შესახებ</a><a href="developers" target="_self">დეველოპერებისთვის</a></div>'
       '<div><b>პროდუქტი</b><a href="#how-it-works" target="_self">როგორ მუშაობს</a>'
       f'<a href="security" target="_self">Firewall</a><a href="{account_path}" target="_self">{account_link}</a></div></div></div>'
       '<div class="ag-lp-footer-bottom"><span>© 2026 Agent Guard</span><span>სადემონსტრაციო ვერსია</span></div>'
       '</footer>')


frame(public=True, workspace=False)

_header()
_hero()
_ticker()
_how_it_works()
_features()
_faq()
_cta_and_footer()
