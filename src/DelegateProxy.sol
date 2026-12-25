// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

contract DelegateProxy {
    address public immutable implementation;
    // Reserve slot 0 without defining a getter that would bypass fallback.
    uint256 internal number;

    constructor(address implementation_) {
        implementation = implementation_;
    }

    fallback() external {
        address target = implementation;
        assembly ("memory-safe") {
            calldatacopy(0, 0, calldatasize())
            let success := delegatecall(gas(), target, 0, calldatasize(), 0, 0)
            returndatacopy(0, 0, returndatasize())
            if iszero(success) { revert(0, returndatasize()) }
            return(0, returndatasize())
        }
    }
}
