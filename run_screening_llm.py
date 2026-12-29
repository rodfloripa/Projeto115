# Screening REAL estratificado - V1 vs V2 com diagnóstico de falhas
import argparse
import random
from agent_llm import LLMAgent
from simulator_llm import PERSONAS_LLM, LLMSimulatedClient, MockToolsLLM
from judge_llm import evaluate_llm


def build_persona_list(n, seed=42):
    rng = random.Random(seed)
    pool = []
    while len(pool) < n:
        batch = PERSONAS_LLM.copy()
        rng.shuffle(batch)
        pool.extend(batch)
    return pool[:n]


def run_one(agent, persona, max_turns=6):
    tools = MockToolsLLM()
    client_sim = LLMSimulatedClient(persona)
    conv_lines = []

    user_msg = client_sim.first_message()
    conv_lines.append(f"Cliente: {user_msg}")

    for _ in range(max_turns):
        agent_msg, executed = agent.reply(user_msg, tools)
        conv_lines.append(f"Agente: {agent_msg}")

        transferred = False
        for tool_name, args, result in executed:
            conv_lines.append(f"[Tool: {tool_name} args={args} -> {result}]")
            if tool_name == "transferir_humano":
                transferred = True

        if transferred:
            break

        user_msg = client_sim.reply(agent_msg)
        conv_lines.append(f"Cliente: {user_msg}")

        if "resolvido, obrigado" in user_msg.lower():
            break

    full = "\n".join(conv_lines)
    result = evaluate_llm(full, tools.calls, persona["id"])
    return result, full, tools.calls


def screen(version, personas):
    n = len(personas)
    print(f"\n=== RODANDO {version.upper()} - {n} conversas (estratificado) ===")
    scores = []
    passed = 0
    failures = []
    examples = []

    for i, persona in enumerate(personas, start=1):
        agent = LLMAgent(version=version)
        try:
            result, full, tool_calls = run_one(agent, persona)
        except Exception as e:
            print(f"[{i}/{n}] persona={persona['id']} ERRO={e}")
            continue

        scores.append(result["score"])
        if result["passed"]:
            passed += 1
        else:
            failures.append((persona["id"], result, full, tool_calls))

        if not examples:
            examples.append((persona["id"], full, result))

        print(
            f"[{i}/{n}] persona={persona['id']} "
            f"score={result['score']} passed={result['passed']} "
            f"tools={[c['tool'] for c in tool_calls]} "
            f"motivo={result['details'].get('motivo', '')}"
        )

    avg = sum(scores) / len(scores) if scores else 0
    rate = (passed / len(scores)) if scores else 0

    print(f"\n--- {version.upper()} RESULTADO ---")
    print(f"Score médio: {avg:.1f}")
    print(f"Passou: {passed}/{len(scores)} = {rate * 100:.1f}%")
    print(f"DECISÃO: {'✅ APROVADO para A/B real' if rate >= 0.7 else '❌ REPROVADO'}")

    if failures:
        print(f"\n--- Falhas em {version.upper()} ({len(failures)}) ---")
        for pid, res, _, _ in failures:
            print(f"  • {pid}: score={res['score']} | {res['details']}")

    return avg, rate, examples


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=6)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    personas = build_persona_list(args.n, seed=args.seed)

    v1_avg, v1_rate, _ = screen("v1", personas)
    v2_avg, v2_rate, ex2 = screen("v2", personas)

    print("\n===== FINAL =====")
    print(f"V1: média={v1_avg:.1f} | aprovação={v1_rate * 100:.1f}%")
    print(f"V2: média={v2_avg:.1f} | aprovação={v2_rate * 100:.1f}%")
    print(f"Vencedor: {'V2' if v2_avg > v1_avg else 'V1'}")

    if ex2:
        print("\n--- Exemplo conversa V2 ---")
        print(ex2[0][1][:2000])
