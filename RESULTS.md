# EIP-7702 gas results / Resultados de gas de EIP-7702

- [English](#english)
- [Español](#español)

## English

### Scope

This benchmark compares **execution after delegation has already been installed**.
The EOA delegation is set up in a separate type-4 transaction. Every result below
is the receipt `gasUsed` of a separate type-2 transaction; authorization and
contract deployment are excluded. The same function selector and arguments are
used for all three targets.

Environment: Foundry/Anvil, Ethereum Prague, chain ID `31337`, Solidity `0.8.30`,
optimizer enabled with `200` runs, and Solidity metadata disabled.

### Results

| Function | Direct `CALL` | Proxy `DELEGATECALL` | Already-delegated EIP-7702 EOA |
| --- | ---: | ---: | ---: |
| `setNumber(7)` — cold storage | 43,491 | 46,252 | 43,491 |
| `setNumber(8)` — warm storage | 26,391 | 29,152 | 26,391 |
| `increment()` — cold storage | 43,415 | 46,173 | 43,415 |
| `increment()` — warm storage | 26,315 | 29,073 | 26,315 |
| `number()` — read | 23,345 | 26,106 | 23,345 |

Gas values include the 21,000 intrinsic transaction gas and the call's calldata
cost. Cold storage means slot 0 holds zero before the call; warm storage means it
holds a nonzero value. Each call is a separate transaction, so EVM account and
storage access tracking starts fresh; cold/warm here refers to persisted slot
values, not to an access list.

### Findings and limits

- The already-delegated EOA cost **exactly the same** as calling the
  implementation directly in all five scenarios.
- The proxy cost **2,761 gas more** for `setNumber` and `number`, and
  **2,758 gas more** for `increment`. These differences are specific to this
  proxy; they are not universal `DELEGATECALL` overhead.
- The proxy routes `number()` through its fallback, not a public getter. The
  proxy and EOA use their own slot 0; the implementation's storage is separate.
- These are top-level calls. EIP-7702 warms the implementation when the EOA is
  the transaction destination; the proxy accesses a cold implementation inside
  its fallback. Calling the EOA from another contract or explicitly warming
  the implementation through an access list can change the result.
- No deployment or authorization cost is included in the table. This is a
  local Anvil benchmark, not a mainnet measurement.

### Reproduce

```sh
python3 script/measure_gas.py
forge test --match-test test_postDelegationExecution -vv
forge test
forge fmt --check
```

Verification: 8 Forge tests passed; the script checked transaction types,
delegation code, the unchanged authority nonce after execution, and storage
values. The optional `python3 script/measure_gas.py --include-setup` command
reports authorization and deployment separately.

## Español

### Alcance

Esta comparativa mide **la ejecución después de instalar la delegación**. La
autorización de la EOA se hace en una transacción tipo 4 separada y previa.
Cada resultado es el `gasUsed` del recibo de una transacción tipo 2 distinta;
no incluye autorización ni despliegue. Se usan el mismo selector y los mismos
argumentos en los tres destinos.

Entorno: Foundry/Anvil, Ethereum Prague, chain ID `31337`, Solidity `0.8.30`,
optimizador activado con `200` ejecuciones y metadata de Solidity desactivada.

### Resultados

| Función | `CALL` directa | `DELEGATECALL` por proxy | EOA ya delegada con EIP-7702 |
| --- | ---: | ---: | ---: |
| `setNumber(7)` — almacenamiento frío | 43.491 | 46.252 | 43.491 |
| `setNumber(8)` — almacenamiento caliente | 26.391 | 29.152 | 26.391 |
| `increment()` — almacenamiento frío | 43.415 | 46.173 | 43.415 |
| `increment()` — almacenamiento caliente | 26.315 | 29.073 | 26.315 |
| `number()` — lectura | 23.345 | 26.106 | 23.345 |

Las cifras incluyen los 21.000 gas intrínsecos de transacción y el coste del
calldata de la llamada. «Frío» significa que el slot 0 vale cero antes de la
operación; «caliente», que vale distinto de cero. Cada llamada es una
transacción independiente: el seguimiento de accesos de la EVM se reinicia.
Frío/caliente se refiere al valor persistido del slot, no a una lista de accesos.

### Conclusiones y límites

- La EOA ya delegada costó **exactamente lo mismo** que llamar directamente a
  la implementación en los cinco escenarios.
- El proxy costó **2.761 gas más** para `setNumber` y `number`, y
  **2.758 gas más** para `increment`. Son diferencias de este proxy concreto,
  no un sobrecoste universal de `DELEGATECALL`.
- El proxy ejecuta `number()` a través de su fallback, no con un getter propio.
  El proxy y la EOA escriben en su propio slot 0; el almacenamiento de la
  implementación es separado.
- Son llamadas externas de primer nivel. EIP-7702 precalienta la implementación
  cuando el destino de la transacción es la EOA; el proxy accede a una
  implementación fría dentro de su fallback. Llamar a la EOA desde otro
  contrato, o precalentar explícitamente la implementación mediante una lista
  de accesos, puede cambiar el resultado.
- La tabla no incluye despliegue ni autorización. Es una medición local en
  Anvil, no en mainnet.

### Reproducir

```sh
python3 script/measure_gas.py
forge test --match-test test_postDelegationExecution -vv
forge test
forge fmt --check
```

Verificación: pasaron 8 pruebas de Forge; el script comprobó los tipos de
transacción, el código de delegación, que el nonce de la autoridad no cambia al
ejecutar y los valores de almacenamiento. El comando opcional
`python3 script/measure_gas.py --include-setup` muestra autorización y
despliegue por separado.
