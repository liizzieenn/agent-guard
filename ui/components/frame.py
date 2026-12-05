"""საერთო ჩარჩო, რომელსაც ყოველი გვერდი პირველ ხაზზე იძახებს: სტილები და მარცხენა ზოლი.

რატომ გვერდიდან და არა app.py-დან: ასე გვერდი თავისთავად სრულია და AppTest-იც ყოველ გაშვებაზე
ხედავს ზოლს (app.py-ში page.run()-მდე დახატულს მეორე გაშვებიდან აღარ აჩვენებს).
"""
from ui import theme
from ui.components.sidebar import sidebar


def frame() -> None:
    theme.inject()
    sidebar()
