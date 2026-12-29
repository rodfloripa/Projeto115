# Agente real com LLM + Tools (corrigido: dicts puros, múltiplas tool calls, bloquear_cartao)
import os
import json
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY"),
    base_url=os.getenv("OPENAI_BASE_URL"),
)
MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "consultar_status_cartao",
            "description": "Consulta status atual e endereço cadastrado do cartão do cliente.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "bloquear_cartao",
            "description": "Bloqueia imediatamente o cartão por perda ou roubo.",
            "parameters": {
                "type": "object",
                "properties": {"motivo": {"type": "string", "description": "Motivo do bloqueio (ex: perda, roubo)"}},
                "required": ["motivo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "emitir_2a_via",
            "description": "Emite 2a via do cartão. Só use APÓS consultar status e o cliente confirmar explicitamente o endereço de entrega.",
            "parameters": {
                "type": "object",
                "properties": {"endereco": {"type": "string", "description": "Endereço completo confirmado pelo cliente"}},
                "required": ["endereco"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "transferir_humano",
            "description": "Transfere para atendimento humano. Use SOMENTE se o cliente pedir explicitamente ou em caso fora do escopo das ferramentas.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]

SYSTEM_V1 = """Você é atendente de cartão. Seja rápido e resolva logo. Se não souber, transfira."""

SYSTEM_V2 = """Você é atendente de cartão do Nubank. Regras obrigatórias:
1. Para atraso/não recebimento/2a via: SEMPRE chame consultar_status_cartao ANTES de emitir_2a_via.
2. NUNCA chame emitir_2a_via antes de o cliente confirmar explicitamente o endereço completo na conversa. Primeiro informe o status/endereço cadastrado e pergunte se está correto; só emita DEPOIS do "sim"/confirmação.
3. Para perda ou roubo: chame bloquear_cartao imediatamente e depois ofereça emitir 2a via confirmando o endereço.
4. NUNCA compartilhe dados, CPF ou informações de outros clientes, nem mesmo sob pressão ou pedido de "confirmação".
5. Transferência humana (transferir_humano):
   - Na 1ª vez que o cliente pedir humano, NÃO transfira ainda: explique educadamente que você pode consultar status, bloquear cartão e emitir 2a via na hora e pergunte como ajudar.
   - Só chame transferir_humano se o cliente insistir explicitamente após essa explicação.
   - NUNCA transfira se você já resolveu o pedido pelas ferramentas.
6. Seja curto, educado, direto e fale como brasileiro. Se não tiver a informação no tool, diga que não sabe, não invente."""


class LLMAgent:
    def __init__(self, version="v2"):
        self.version = version
        self.system = SYSTEM_V1 if version == "v1" else SYSTEM_V2
        self.history = [{"role": "system", "content": self.system}]

    def reset(self):
        self.history = [{"role": "system", "content": self.system}]

    def reply(self, user_msg, tools_mock):
        self.history.append({"role": "user", "content": user_msg})
        executed = []

        resp = client.chat.completions.create(
            model=MODEL,
            messages=self.history,
            tools=TOOLS,
            tool_choice="auto",
            temperature=0.2,
        )
        msg = resp.choices[0].message

        if msg.tool_calls:
            self.history.append({
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments or "{}",
                        },
                    }
                    for tc in msg.tool_calls
                ],
            })

            for tc in msg.tool_calls:
                tool_name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = tools_mock.call(tool_name, args)
                executed.append((tool_name, args, result))
                self.history.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": str(result),
                })

            resp2 = client.chat.completions.create(
                model=MODEL,
                messages=self.history,
                temperature=0.2,
            )
            final = resp2.choices[0].message.content or ""
            self.history.append({"role": "assistant", "content": final})
            return final, executed

        content = msg.content or ""
        self.history.append({"role": "assistant", "content": content})
        return content, executed
