# agent/ — Shopping Agent (ლიზი)

შემდეგი ნაბიჯი. გეგმა:
- `agent/loop.py`: საკუთარი tool-use ციკლი Claude API-ზე (ფრეიმვორკების გარეშე), ქართული system prompt.
- `agent/mcp_client.py`: MCP კლიენტი ორივე მაღაზიისთვის (STORE_A_MCP_URL, STORE_B_MCP_URL).
- `agent/guard_tools.py`: propose_intent / request_cart_mandate / request_payment (contracts/mcp_tools_agent_guard.json).
- ყოველი მაღაზიის tool-ის პასუხი ჯერ `POST /firewall/inspect`-ზე გადის; აგენტი მხოლოდ sanitized_content-ს ხედავს.
