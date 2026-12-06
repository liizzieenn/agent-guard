"""„ყველაფერი": ყოველ ნივთს მაღაზიის დაბრუნების წესი ახლავს (აგენტი მას ყიდვამდე ეუბნება მომხმარებელს)."""
from server.api_shop import return_policy_ka


def test_return_policy_text():
    assert "14 დღის" in return_policy_ka(14)
    assert "არ ხდება" in return_policy_ka(0)
