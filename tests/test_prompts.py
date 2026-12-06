from agent.prompts import SYSTEM_KA

PROMPT = " ".join(SYSTEM_KA.split())


def test_personal_memory_is_account_scoped_and_excludes_sensitive_data():
    assert "გამოიძახე get_personal_context და გამოიყენე მხოლოდ მისი ანგარიშის ჩანაწერები" in PROMPT
    assert "მისამართი, ტელეფონი და ბარათი არასოდეს შეინახო" in PROMPT


def test_subscription_plans_are_saved_records_not_active_store_subscriptions():
    assert "ამ აგენტს მაღაზიაში გამოწერის გააქტიურება, პერიოდული შეკვეთის მოწყობა ან თანხის ჩამოჭრა არ" in PROMPT
    assert "მხოლოდ Agent Guard-ის ჩანაწერს შლის" in PROMPT


def test_return_policy_and_invoice_require_verified_store_order_data():
    assert "თუ return_policy_ka არის, გადმოეცი ზუსტად" in PROMPT
    assert "დაბრუნების პირობა ვერ გადავამოწმე" in PROMPT
    assert "გადახდის მეთოდი წინასწარ" in PROMPT
    assert "ნუ გამოიტან დასკვნას ზოგადი პოლიტიკიდან" in PROMPT
    assert "მხოლოდ ამ საუბარში დასრულებულ" in PROMPT
    assert "მის შიგთავსს ნუ დააკოპირებ ჩატში" in PROMPT
