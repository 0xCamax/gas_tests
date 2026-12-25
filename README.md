# Gas: ejecución después de delegar con EIP-7702

Pruebas con Foundry para Ethereum (Prague, Solidity 0.8.30). El objetivo es
comparar el gas de **llamar funciones ya después de instalar la delegación**,
sin incluir el gas de autorizar ni de desplegar.

Informe bilingüe: [RESULTS.md](./RESULTS.md).

```sh
python3 script/measure_gas.py
forge test --match-test test_postDelegationExecution -vv
forge test
forge fmt --check
```

El script usa solo la biblioteca estándar de Python y `forge`, `cast` y
`anvil`. Arranca un nodo local temporal; no requiere claves reales ni una red
pública. La autorización se hace en una transacción tipo 4 separada y previa.
Cada resultado es el `gasUsed` de una transacción tipo 2 distinta, con los
mismos selector y argumentos en los tres destinos. Se comprueban recibos,
código de delegación, nonce y almacenamiento.

## Resultados: ejecución posterior

Anvil, Prague, chain ID 31337; optimizador activado (`200` runs), sin metadata
de Solidity. `setNumber` escribe un valor no cero; `increment` suma uno;
`number` lee el slot 0. «Frío» significa slot con valor cero antes de la
operación; «caliente», con valor no cero. Cada transacción empieza con sus
propios accesos de EVM: el almacenamiento persistente es lo que se considera
frío/caliente, no la lista de accesos de esa transacción.

| Función | `CALL` directa al contrato | `DELEGATECALL` por proxy | EIP-7702, EOA ya delegada |
| --- | ---: | ---: | ---: |
| `setNumber(7)`, slot frío | 43.491 | 46.252 | 43.491 |
| `setNumber(8)`, slot caliente | 26.391 | 29.152 | 26.391 |
| `increment()`, slot frío | 43.415 | 46.173 | 43.415 |
| `increment()`, slot caliente | 26.315 | 29.073 | 26.315 |
| `number()`, lectura | 23.345 | 26.106 | 23.345 |

**Conclusión:** en estas llamadas top-level, ejecutar una función de una EOA
ya delegada cuesta **exactamente lo mismo que llamar directamente a la
implementación**. El proxy probado cuesta **2.761 gas más** para `setNumber`
y `number`, y **2.758 gas más** para `increment`. Las diferencias son del
proxy concreto y no una constante universal de `DELEGATECALL`.

El proxy usa `DELEGATECALL` y reserva el slot 0 para el mismo `number`. Su
dirección inmutable no ocupa almacenamiento. La lectura `number()` también
atraviesa el fallback del proxy, no un getter propio. La EOA y el proxy
escriben en su propio almacenamiento, no en el de la implementación. El
script comprueba esto con el valor de los tres destinos.

Estas son llamadas externas top-level. La EIP-7702 precalienta la
implementación cuando el destino de la transacción es la EOA delegada; el
proxy, en cambio, necesita acceder a la implementación fría dentro de su
fallback en cada transacción. Llamar a la EOA desde otro contrato, o usar
una lista de accesos para precalentar la implementación, puede cambiar el
resultado. Los números incluyen los 21.000 gas de transacción y el calldata
de cada llamada; no se ha sumado ninguna autorización.

## Opcional: instalación y despliegue

```sh
python3 script/measure_gas.py --include-setup
```

Estos escenarios son secundarios y están separados de los resultados de
ejecución anterior: autorización nueva, cuenta existente, reemplazo,
revocación y despliegue de `Counter` y del proxy. No hay que usar
`attachDelegation` de Forge para medir gas de autorización: el cheatcode no
cobra el coste de autorización ni actualiza el nonce como una transacción
real. Por eso el script usa transacciones tipo 4 reales para el setup.

Referencias: [EIP-7702](https://eips.ethereum.org/EIPS/eip-7702) y
[EIP-2929](https://eips.ethereum.org/EIPS/eip-2929).
