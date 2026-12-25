// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

contract Counter {
    uint256 public number;

    function setNumber(uint256 value) external {
        number = value;
    }

    function increment() external {
        number += 1;
    }
}
