# **Plan de Pruebas para el Agente de IA (Planner-Executor)**

Este documento detalla una serie de pruebas para validar la robustez y la lógica de la nueva arquitectura del agente. Para cada caso, ejecuta la prueba enviando el "Mensaje del Usuario" y luego revisa el archivo app.log para comparar el comportamiento real con el esperado.

### **Caso de Prueba 01: Flujo Exitoso (Búsqueda por Detalles)**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | T01\_HAPPY\_PATH\_DETAILS |
| **Escenario** | El usuario proporciona toda la información necesaria para una búsqueda directa y exitosa en la base de datos.a |
| **Mensaje del Usuario (Input)** | Necesito la bomba de agua para un Hyundai Elantra 2007 motor G4GC |
| **Comportamiento Esperado** | 1\. Plan 1: El Planner debe generar una acción RUN\_TOOL con tool\_name: "search\_parts\_by\_details" y los parámetros correctos. 2\. Observación 1: El Executor debe encontrar resultados en la base de datos, y la observación contendrá un resumen de los repuestos encontrados. 3\. Plan 2: El Planner debe ver los resultados y generar una acción RESPOND\_USER con un mensaje para el cliente listando las opciones. 4\. Resultado: El bucle termina y el usuario recibe la lista de bombas de agua. (Total de pasos: 2\) |

### **Caso de Prueba 02: Flujo Exitoso Multi-Paso (Uso de VIN)**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | T02\_HAPPY\_PATH\_VIN |
| **Escenario** | El usuario proporciona un VIN, forzando al agente a usar dos herramientas en secuencia. **Nota:** Debes usar un VIN real que pueda ser decodificado por Google. |
| **Mensaje del Usuario (Input)** | busco el filtro de aceite para el vin \[AQUÍ\_UN\_VIN\_VÁLIDO\_DE\_17\_DÍGITOS\] |
| **Comportamiento Esperado** | 1\. Plan 1: La primera acción debe ser RUN\_TOOL con tool\_name: "search\_google\_for\_oem". 2\. Observación 1: El resultado debe ser la información del vehículo (Marca, Modelo, Año) obtenida de Google. 3\. Plan 2: El Planner debe usar la información de la observación anterior para planificar una nueva acción RUN\_TOOL con tool\_name: "search\_parts\_by\_details". 4\. Observación 2: La búsqueda en la base de datos debe devolver resultados para el filtro de aceite. 5\. Plan 3: La acción final debe ser RESPOND\_USER con las opciones encontradas. 6\. Resultado: El agente demuestra un razonamiento de múltiples pasos. (Total de pasos: 3\) |

### **Caso de Prueba 03: Recopilación de Información**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | T03\_ASK\_USER |
| **Escenario** | El usuario da información incompleta, forzando al agente a pedir más datos. |
| **Mensaje del Usuario (Input)** | Vendes filtros para un Toyota Yaris? |
| **Comportamiento Esperado** | 1\. Plan 1: El Planner debe identificar que falta un dato crítico (el año) y generar una acción ASK\_USER con message\_to\_user preguntando por el año del vehículo. 2\. Resultado: El bucle termina inmediatamente y se le pregunta al usuario por la información faltante. (Total de pasos: 1\) |

### **Caso de Prueba 04: Flujo de Fallo (Sin Resultados) y Creación de Lead**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | T04\_NO\_RESULTS\_LEAD |
| **Escenario** | El usuario busca una pieza que no existe en la base de datos, lo que debería llevar a la creación de un lead. |
| **Mensaje del Usuario (Input)** | Busco el condensador de fluzo para un DeLorean de 1985 |
| **Comportamiento Esperado** | 1\. Plan 1: RUN\_TOOL con search\_parts\_by\_details para "condensador de fluzo". 2\. Observación 1: "La búsqueda... no devolvió resultados." 3\. Plan 2: El Planner, al ver que la búsqueda falló, debe decidir crear un lead. La acción debe ser CREATE\_LEAD con un mensaje informando al usuario que un ejecutivo lo contactará. 4\. Resultado: El agente identifica un fallo y escala correctamente a un humano. (Total de pasos: 2\) |

### **Caso de Prueba 05: Robustez ante Errores de Tipeo**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | T05\_TYPO\_CORRECTION |
| **Escenario** | El usuario comete varios errores de tipeo en su consulta. |
| **Mensaje del Usuario (Input)** | ola nezesito la enpaketadura de la culata para un chevrolet corsa 2005 |
| **Comportamiento Esperado** | 1\. Plan 1: El Planner debe demostrar su capacidad de entender el lenguaje natural. La acción debe ser RUN\_TOOL con search\_parts\_by\_details, pero los parameters deben estar corregidos: part\_description: "empaquetadura de culata", vehicle\_brand: "Chevrolet", etc. 2\. Resultado: El agente corrige los datos antes de ejecutar la herramienta, llevando a una búsqueda exitosa. |

