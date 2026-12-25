#!/usr/bin/env python3
"""Measure functions after EIP-7702 delegation with real transactions on Anvil."""

import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parent.parent
SENDER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
RECIPIENT = "0x0000000000000000000000000000000000000b0b"
ZERO = "0x" + "00" * 20
CHAIN_ID = 31337


def command(*args):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{args}: {result.stderr}")
    if not result.stdout.strip() and result.stderr.strip():
        return result.stderr.strip()
    return result.stdout.strip()


def rpc(url, method, *params):
    return json.loads(command("cast", "rpc", "-r", url, method, *params))


def address(key):
    return command("cast", "wallet", "address", key)


def key(value):
    return f"0x{value:064x}"


def authorization(url, key_value, target, nonce):
    return command(
        "cast", "wallet", "sign-auth", target, "--private-key", key_value,
        "--rpc-url", url, "--nonce", str(nonce), "--chain", str(CHAIN_ID),
    )


def send(url, *args):
    result = command(
        "cast", "send", "-r", url, "--private-key", SENDER_KEY, "--json", "--force", *args
    )
    if not result:
        raise RuntimeError(f"cast send returned no transaction hash: {args}")
    try:
        result = json.loads(result)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"cast send output: {result!r}") from error
    tx_hash = result if isinstance(result, str) else result["transactionHash"]
    receipt = rpc(url, "eth_getTransactionReceipt", tx_hash)
    assert receipt["status"] == "0x1", receipt
    return receipt


def gas(receipt):
    return int(receipt["gasUsed"], 16)


def code(url, target):
    return rpc(url, "eth_getCode", target, "latest")


def nonce(url, target):
    return int(rpc(url, "eth_getTransactionCount", target, "latest"), 16)


def storage(url, target):
    return int(rpc(url, "eth_getStorageAt", target, "0x0", "latest"), 16)


def deploy(url, contract, constructor=""):
    artifact = json.loads((ROOT / "out" / f"{contract}.sol" / f"{contract}.json").read_text())
    creation = artifact["bytecode"]["object"] + constructor
    receipt = send(url, "--create", creation)
    assert int(receipt["type"], 16) == 2, receipt
    return receipt["contractAddress"], gas(receipt)


def call(url, target, selector, value=None, auth=None):
    args = [target, selector]
    if value is not None:
        args.append(str(value))
    if auth is not None:
        args.extend(["--auth", auth])
    return send(url, *args)


def empty(url, auth=None):
    args = [RECIPIENT]
    if auth is not None:
        args.extend(["--auth", auth])
    return send(url, *args)


def report(label, receipt):
    value = gas(receipt)
    print(f"{label:<53} {value:>8,} gas   tx type {int(receipt['type'], 16)}")
    return value


def assert_equal(label, actual, expected):
    assert actual == expected, f"{label}: expected {expected!r}, got {actual!r}"


def assert_tx_type(receipt, expected):
    assert_equal("transaction type", int(receipt["type"], 16), expected)


def log_code_size(url, label, target):
    size = (len(code(url, target)) - 2) // 2
    print(f"{label} runtime: {size} bytes")


def measure_execution(url):
    implementation, _ = deploy(url, "Counter")
    proxy, _ = deploy(url, "DelegateProxy", implementation[2:].rjust(64, "0"))
    authority_key = key(0xA11CE)
    authority = address(authority_key)
    signed = authorization(url, authority_key, implementation, 0)
    setup = empty(url, signed)
    assert_tx_type(setup, 4)
    assert_equal("authority delegation", code(url, authority), "0xef0100" + implementation[2:])
    assert_equal("authority nonce after setup", nonce(url, authority), 1)
    targets = [("CALL directa", implementation), ("DELEGATECALL proxy", proxy), ("EIP-7702 EOA", authority)]

    print("\nEXECUTION AFTER DELEGATION / RECEIPT gasUsed (Anvil, Prague, chain 31337)")
    print("Authorization: separate prior type-4 transaction (not in the results below).")
    print("Each row is a separate type-2 transaction; values and selectors are identical.")
    print("Cold/warm refers to the storage value (0/nonzero), not the transaction access list.")
    print(f"{'Function / target':<53} {'Gas':>8}")

    def run_scenario(label, selector, value=None):
        results = {}
        for name, target in targets:
            receipt = call(url, target, selector, value)
            assert_tx_type(receipt, 2)
            results[name] = gas(receipt)
            print(f"{label + ' / ' + name:<53} {results[name]:>8,}")
        assert_equal("EOA vs direct " + label, results["EIP-7702 EOA"], results["CALL directa"])
        expected_overhead = 2_758 if selector == "increment()" else 2_761
        assert_equal("proxy vs direct " + label, results["DELEGATECALL proxy"] - results["CALL directa"], expected_overhead)
        return results

    run_scenario("setNumber(7) cold", "setNumber(uint256)", 7)
    for _, target in targets:
        assert_equal("cold setNumber storage", storage(url, target), 7)

    run_scenario("setNumber(8) warm", "setNumber(uint256)", 8)
    for _, target in targets:
        assert_equal("warm setNumber storage", storage(url, target), 8)

    run_scenario("increment() warm", "increment()")
    for _, target in targets:
        assert_equal("warm increment storage", storage(url, target), 9)

    run_scenario("number() read", "number()")
    assert_equal("authority nonce unchanged by calls", nonce(url, authority), 1)

    for _, target in targets:
        call(url, target, "setNumber(uint256)", 0)
        assert_equal("reset storage", storage(url, target), 0)

    run_scenario("increment() cold", "increment()")
    for _, target in targets:
        assert_equal("cold increment storage", storage(url, target), 1)

    print("\nDIFFERENCES")
    print("  EIP-7702 EOA vs direct CALL: 0 gas for each function.")
    print("  EIP-7702 EOA vs DELEGATECALL proxy: -2,761 gas (setNumber/number); -2,758 gas (increment).")
    print("  The proxy routes number() through fallback, not a public getter.")


def measure_setup(url):
    implementation, implementation_deploy = deploy(url, "Counter")
    proxy, proxy_deploy = deploy(url, "DelegateProxy", implementation[2:].rjust(64, "0"))
    assert_equal("Counter deployment gas", implementation_deploy, 93_679)
    assert_equal("DelegateProxy deployment gas", proxy_deploy, 90_634)
    selector = "setNumber(uint256)"
    print("\nTRANSACTIONS / RECEIPT gasUsed (Anvil, Prague, chain 31337)")
    print(f"{'Counter CREATE (full transaction)':<53} {implementation_deploy:>8,} gas   tx type 2")
    print(f"{'DelegateProxy CREATE (full transaction)':<53} {proxy_deploy:>8,} gas   tx type 2")
    print(f"Implementation: {implementation}")
    print(f"Proxy:          {proxy}")
    log_code_size(url, "Counter", implementation)
    log_code_size(url, "DelegateProxy", proxy)

    baseline = report("Empty call (no authorization)", empty(url))
    assert_equal("empty call gas", baseline, 21_000)

    cold_key = key(0xA11CE)
    cold_authority = address(cold_key)
    assert_equal("cold authority code", code(url, cold_authority), "0x")
    assert_equal("cold authority nonce", nonce(url, cold_authority), 0)
    signed = authorization(url, cold_key, implementation, 0)
    first = empty(url, signed)
    assert_tx_type(first, 4)
    first_gas = report("EIP-7702: first authorization, empty call (cold)", first)
    assert_equal("delegation code", code(url, cold_authority), "0xef0100" + implementation[2:])
    assert_equal("authority nonce after authorization", nonce(url, cold_authority), 1)
    assert_equal("cold authority surcharge", first_gas - baseline, 25_000)

    replacement_key = key(0xB0B2)
    replacement_authority = address(replacement_key)
    rpc(url, "anvil_setBalance", replacement_authority, "0x1")
    rpc(url, "anvil_setNonce", replacement_authority, "0x1")
    assert_equal("existing authority code", code(url, replacement_authority), "0x")
    signed = authorization(url, replacement_key, implementation, 1)
    existing = empty(url, signed)
    assert_tx_type(existing, 4)
    existing_gas = report("EIP-7702: first authorization, empty call (existing)", existing)
    assert_equal("existing authority code", code(url, replacement_authority), "0xef0100" + implementation[2:])
    assert_equal("existing authority nonce", nonce(url, replacement_authority), 2)
    assert_equal("existing authority surcharge", existing_gas - baseline, 15_800)

    second = empty(url, authorization(url, cold_key, proxy, 1))
    assert_tx_type(second, 4)
    second_gas = report("EIP-7702: replace delegation, empty call", second)
    assert_equal("replacement code", code(url, cold_authority), "0xef0100" + proxy[2:])
    assert_equal("replacement nonce", nonce(url, cold_authority), 2)
    assert_equal("replacement surcharge", second_gas - baseline, 15_800)

    revoked = empty(url, authorization(url, cold_key, ZERO, 2))
    assert_tx_type(revoked, 4)
    revoked_gas = report("EIP-7702: revoke delegation, empty call", revoked)
    assert_equal("revoked code", code(url, cold_authority), "0x")
    assert_equal("revoked nonce", nonce(url, cold_authority), 3)
    assert_equal("revocation surcharge", revoked_gas - baseline, 15_800)

    active_key = key(0xD00D)
    active_authority = address(active_key)
    rpc(url, "anvil_setBalance", active_authority, "0x1")
    rpc(url, "anvil_setNonce", active_authority, "0x1")
    active_execution = call(
        url, active_authority, selector, 13, authorization(url, active_key, implementation, 1)
    )
    assert_tx_type(active_execution, 4)
    active_execution_gas = report("EIP-7702: authorize existing EOA + setNumber (cold)", active_execution)
    assert_equal("existing authority counter", storage(url, active_authority), 13)
    assert_equal("existing authority execution nonce", nonce(url, active_authority), 2)

    execution_key = key(0xC0DE)
    execution_authority = address(execution_key)
    signed = authorization(url, execution_key, implementation, 0)
    initial_execution = call(url, execution_authority, selector, 7, signed)
    assert_tx_type(initial_execution, 4)
    initial_execution_gas = report("EIP-7702: authorize + setNumber (cold EOA/slot)", initial_execution)
    assert_equal("authority counter", storage(url, execution_authority), 7)
    assert_equal("implementation counter remains zero", storage(url, implementation), 0)
    assert_equal("cold authorization and execution gas", initial_execution_gas, 68_491)

    regular = call(url, execution_authority, selector, 8)
    assert_tx_type(regular, 2)
    regular_gas = report("EIP-7702: setNumber after authorization (warm slot)", regular)
    assert_equal("authority counter", storage(url, execution_authority), 8)
    assert_equal("delegated warm execution gas", regular_gas, 26_391)

    normal_cold = call(url, implementation, selector, 9)
    assert_tx_type(normal_cold, 2)
    normal_cold_gas = report("Direct CALL: setNumber (cold slot)", normal_cold)
    assert_equal("direct cold execution gas", normal_cold_gas, 43_491)
    normal_warm = call(url, implementation, selector, 10)
    normal_warm_gas = report("Direct CALL: setNumber (warm slot)", normal_warm)
    assert_equal("direct counter", storage(url, implementation), 10)
    assert_equal("direct warm execution gas", normal_warm_gas, 26_391)
    assert_equal("existing authorization with execution surcharge", active_execution_gas - normal_cold_gas, 12_500)

    proxy_cold = call(url, proxy, selector, 11)
    assert_tx_type(proxy_cold, 2)
    proxy_cold_gas = report("DELEGATECALL proxy: setNumber (cold slot)", proxy_cold)
    assert_equal("proxy counter", storage(url, proxy), 11)
    assert_equal("implementation counter unchanged", storage(url, implementation), 10)
    assert_equal("proxy cold execution gas", proxy_cold_gas, 46_252)
    proxy_warm = call(url, proxy, selector, 12)
    proxy_warm_gas = report("DELEGATECALL proxy: setNumber (warm slot)", proxy_warm)
    assert_equal("proxy counter", storage(url, proxy), 12)
    assert_equal("proxy warm execution gas", proxy_warm_gas, 29_152)

    print("\nDIFFERENCES")
    print(f"  Authorization surcharge: cold {first_gas - baseline:,}; existing {existing_gas - baseline:,}")
    print(f"  Authorization surcharge with setNumber (existing): {active_execution_gas - normal_cold_gas:,}")
    print(f"  EIP-7702 execution vs direct CALL (warm slot): {regular_gas - normal_warm_gas:+,} gas")
    print(f"  EIP-7702 execution vs proxy DELEGATECALL (warm slot): {regular_gas - proxy_warm_gas:+,} gas")
    print(f"  Proxy vs direct CALL (cold slot): {proxy_cold_gas - normal_cold_gas:+,} gas")
    print(f"  Counter CREATE vs cold authorization-only: {implementation_deploy - first_gas:+,} gas")
    print(f"  EIP-7702 cold auth + setNumber vs Counter CREATE: {initial_execution_gas - implementation_deploy:+,} gas")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-setup", action="store_true", help="also report authorization and deployment gas")
    args = parser.parse_args()
    command("forge", "build")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile(mode="w+") as log:
        process = subprocess.Popen(
            ["anvil", "--host", "127.0.0.1", "--port", str(port), "--hardfork",
             "prague", "--chain-id", str(CHAIN_ID), "--silent"],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(100):
                if process.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(log.read())
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Anvil did not become ready")
            assert_equal("Anvil chain ID", rpc(url, "eth_chainId"), hex(CHAIN_ID))
            if args.include_setup:
                measure_setup(url)
            else:
                measure_execution(url)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    main()
