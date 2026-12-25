// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

import {Test} from "forge-std/Test.sol";
import {Vm} from "forge-std/Vm.sol";
import {console2} from "forge-std/console2.sol";
import {Counter} from "../src/Counter.sol";
import {DelegateProxy} from "../src/DelegateProxy.sol";

contract DelegationGasTest is Test {
    uint256 internal constant AUTHORITY_KEY = 0xA11CE;
    address internal constant RECIPIENT = address(0xB0B);
    address internal constant NO_IMPLEMENTATION = address(0);
    bytes internal constant DELEGATION_PREFIX = hex"ef0100";

    Counter internal implementation;
    DelegateProxy internal proxy;
    address internal authority;

    function setUp() public {
        authority = vm.addr(AUTHORITY_KEY);
        implementation = new Counter();
        proxy = new DelegateProxy(address(implementation));
    }

    function test_delegatecallExecution() public {
        vm.cool(address(proxy));
        vm.cool(address(implementation));
        vm.coolSlot(address(proxy), bytes32(0));
        uint256 before = gasleft();
        Counter(address(proxy)).setNumber(7);
        uint256 callGas = before - gasleft();
        Vm.Gas memory frame = vm.lastFrameGas();
        assertEq(Counter(address(proxy)).number(), 7);
        assertEq(implementation.number(), 0);
        logGas("DELEGATECALL: setNumber cold", callGas, frame);

        vm.cool(address(proxy));
        vm.cool(address(implementation));
        before = gasleft();
        Counter(address(proxy)).setNumber(8);
        callGas = before - gasleft();
        frame = vm.lastFrameGas();
        assertEq(Counter(address(proxy)).number(), 8);
        logGas("DELEGATECALL: setNumber warm", callGas, frame);
    }

    function test_postDelegationExecution() public {
        vm.signAndAttachDelegation(address(implementation), AUTHORITY_KEY);
        (bool ok,) = RECIPIENT.call("");
        assertTrue(ok);
        assertEq(authority.code, abi.encodePacked(DELEGATION_PREFIX, implementation));

        address[3] memory targets = [address(implementation), address(proxy), authority];
        for (uint256 i = 0; i < targets.length; ++i) {
            vm.cool(targets[i]);
            vm.cool(address(implementation));
            vm.coolSlot(targets[i], bytes32(0));
            uint256 before = gasleft();
            Counter(targets[i]).setNumber(7);
            uint256 callGas = before - gasleft();
            Vm.Gas memory frame = vm.lastFrameGas();
            assertEq(Counter(targets[i]).number(), 7);
            logGas(
                i == 0
                    ? "CALL: setNumber cold"
                    : i == 1
                        ? "DELEGATECALL: setNumber cold"
                        : "EIP-7702: setNumber cold (after separate authorization)",
                callGas,
                frame
            );
        }

        for (uint256 i = 0; i < targets.length; ++i) {
            vm.cool(targets[i]);
            vm.cool(address(implementation));
            uint256 before = gasleft();
            Counter(targets[i]).increment();
            uint256 callGas = before - gasleft();
            Vm.Gas memory frame = vm.lastFrameGas();
            assertEq(Counter(targets[i]).number(), 8);
            logGas(
                i == 0
                    ? "CALL: increment warm"
                    : i == 1
                        ? "DELEGATECALL: increment warm"
                        : "EIP-7702: increment warm (after separate authorization)",
                callGas,
                frame
            );
        }

        for (uint256 i = 0; i < targets.length; ++i) {
            vm.cool(targets[i]);
            vm.cool(address(implementation));
            vm.coolSlot(targets[i], bytes32(0));
            uint256 before = gasleft();
            uint256 value = Counter(targets[i]).number();
            uint256 callGas = before - gasleft();
            Vm.Gas memory frame = vm.lastFrameGas();
            assertEq(value, 8);
            logGas(
                i == 0
                    ? "CALL: number read"
                    : i == 1 ? "DELEGATECALL: number read" : "EIP-7702: number read (after separate authorization)",
                callGas,
                frame
            );
        }
    }

    function test_eip7702AuthorizationAndExecution() public {
        assertEq(authority.code.length, 0);
        assertEq(vm.getNonce(authority), 0);
        vm.cool(authority);
        vm.cool(address(implementation));
        vm.coolSlot(authority, bytes32(0));
        vm.signAndAttachDelegation(address(implementation), AUTHORITY_KEY);
        uint256 before = gasleft();
        Counter(authority).setNumber(7);
        uint256 callGas = before - gasleft();
        Vm.Gas memory frame = vm.lastFrameGas();
        assertEq(authority.code, abi.encodePacked(DELEGATION_PREFIX, implementation));
        assertEq(Counter(authority).number(), 7);
        assertEq(implementation.number(), 0);
        logGas("EIP-7702: authorize + setNumber (cold EOA)", callGas, frame);

        vm.cool(authority);
        vm.cool(address(implementation));
        before = gasleft();
        Counter(authority).setNumber(8);
        callGas = before - gasleft();
        frame = vm.lastFrameGas();
        assertEq(Counter(authority).number(), 8);
        logGas("EIP-7702: setNumber after authorization (warm slot)", callGas, frame);
    }

    function test_eip7702AuthorizationOnly() public {
        Vm.SignedDelegation memory authorization = vm.signDelegation(address(implementation), AUTHORITY_KEY);
        assertEq(authorization.nonce, 0);
        vm.attachDelegation(authorization);
        uint256 before = gasleft();
        (bool ok,) = RECIPIENT.call("");
        uint256 callGas = before - gasleft();
        Vm.Gas memory frame = vm.lastFrameGas();
        assertTrue(ok);
        assertEq(authority.code, abi.encodePacked(DELEGATION_PREFIX, implementation));
        logGas("EIP-7702: authorize only, empty call", callGas, frame);
    }

    function test_eip7702AuthorizationExistingAccount() public {
        vm.deal(authority, 1 ether);
        assertEq(authority.code.length, 0);
        vm.signAndAttachDelegation(address(implementation), AUTHORITY_KEY);
        uint256 before = gasleft();
        (bool ok,) = RECIPIENT.call("");
        uint256 callGas = before - gasleft();
        Vm.Gas memory frame = vm.lastFrameGas();
        assertTrue(ok);
        assertEq(authority.code, abi.encodePacked(DELEGATION_PREFIX, implementation));
        logGas("EIP-7702: authorize existing EOA, empty call", callGas, frame);
    }

    function test_eip7702ReauthorizationAndRevocation() public {
        vm.signAndAttachDelegation(address(implementation), AUTHORITY_KEY);
        (bool ok,) = RECIPIENT.call("");
        assertTrue(ok);

        Counter replacement = new Counter();
        Vm.SignedDelegation memory authorization = vm.signAndAttachDelegation(address(replacement), AUTHORITY_KEY, 1);
        uint256 before = gasleft();
        (ok,) = RECIPIENT.call("");
        uint256 callGas = before - gasleft();
        Vm.Gas memory frame = vm.lastFrameGas();
        assertTrue(ok);
        assertEq(authority.code, abi.encodePacked(DELEGATION_PREFIX, replacement));
        assertEq(authorization.nonce, 1);
        logGas("EIP-7702: replace delegation, empty call", callGas, frame);

        authorization = vm.signAndAttachDelegation(NO_IMPLEMENTATION, AUTHORITY_KEY, 2);
        before = gasleft();
        (ok,) = RECIPIENT.call("");
        callGas = before - gasleft();
        frame = vm.lastFrameGas();
        assertTrue(ok);
        assertEq(authority.code.length, 0);
        assertEq(authorization.nonce, 2);
        logGas("EIP-7702: revoke delegation, empty call", callGas, frame);
    }

    function test_normalDeployment() public {
        uint256 before = gasleft();
        Counter deployed = new Counter();
        uint256 callGas = before - gasleft();
        Vm.Gas memory frame = vm.lastFrameGas();
        assertEq(deployed.number(), 0);
        assertGt(address(deployed).code.length, 0);
        assertEq(address(deployed).code.length, address(implementation).code.length);
        logGas("CREATE: Counter", callGas, frame);
        logDeployment("Counter", type(Counter).creationCode);
    }

    function test_proxyDeployment() public {
        uint256 before = gasleft();
        DelegateProxy deployed = new DelegateProxy(address(implementation));
        uint256 callGas = before - gasleft();
        Vm.Gas memory frame = vm.lastFrameGas();
        assertEq(deployed.implementation(), address(implementation));
        assertGt(address(deployed).code.length, 0);
        logGas("CREATE: DelegateProxy", callGas, frame);
        logDeployment("DelegateProxy", abi.encodePacked(type(DelegateProxy).creationCode, implementation));
    }

    function logGas(string memory name, uint256 callGas, Vm.Gas memory frame) internal pure {
        console2.log(name);
        console2.log("  caller gasleft delta:", callGas);
        console2.log("  frame gasTotalUsed:", frame.gasTotalUsed);
        console2.log("  frame gasRefunded:", frame.gasRefunded);
    }

    function logDeployment(string memory name, bytes memory creationCode) internal pure {
        uint256 calldataGas = 0;
        for (uint256 i = 0; i < creationCode.length; ++i) {
            calldataGas += creationCode[i] == 0 ? 4 : 16;
        }
        console2.log(name, "creation code bytes:", creationCode.length);
        console2.log("  init-code calldata gas (4/16):", calldataGas);
        console2.log("  21,000 + init-code calldata gas:", 21_000 + calldataGas);
    }
}
