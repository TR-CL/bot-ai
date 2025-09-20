# **Plan de Pruebas para Agente con Tool-Calling**

## **Introducción**

Este documento detalla un conjunto de casos de prueba para validar la lógica, robustez y comportamiento del agente de WhatsApp. La arquitectura actual se basa en un ciclo de tool-calling, donde el LLM decide si responde al usuario o si llama a una o más herramientas.

**Metodología de Prueba:** Para cada caso, envía el "Mensaje de Entrada" al webhook de la aplicación. Luego, analiza el app.log (especialmente los logs del WhatsAppService y ToolExecutor) para verificar que el comportamiento observado coincide con el esperado.

### **Caso 01: Flujo Exitoso \- Búsqueda por OEM**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | TC01\_SUCCESS\_OEM |
| **Objetivo** | Validar la ruta más directa y precisa: el usuario proporciona un número de parte (OEM) y el sistema lo encuentra. |
| **Mensaje de Entrada** | busco el repuesto con oem 25100-23001 |
| **Comportamiento Esperado** | 1\. **LLM \- Turno 1:** El LLM debe generar un tool\_
calls que contenga una única llamada a la herramienta search\_parts\_by\_oem con los argumentos {"oem": "25100-23001"}. |

2. **Executor:** La herramienta se ejecuta y devuelve los resultados de la base de datos (basado en el archivo productos.txt que me compartiste, debería encontrar la "Bomba De Agua").  
3. **LLM \- Turno 2:** Con los resultados de la herramienta en el contexto, el LLM debe generar una respuesta final para el usuario, listando la "Bomba De Agua ONNURI" encontrada.  
4. **Resultado Final (Usuario):** El usuario recibe un mensaje con las opciones encontradas, incluyendo la marca y el OEM. |

### **Caso 02: Flujo Exitoso \- Búsqueda por Detalles**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | TC02\_SUCCESS\_DETAILS |
| **Objetivo** | Probar el flujo de búsqueda por descripción, marca, modelo y año. |
| **Mensaje de Entrada** | tienes la bomba de embrague para un hyundai elantra del año 2007? |
| **Comportamiento Esperado** | 1\. **LLM \- Turno 1:** El LLM debe generar un tool\_calls para search\_parts\_by\_details con argumentos similares a {"part\_description": "bomba de embrague", "vehicle\_brand": "Hyundai", "vehicle\_model": "Elantra", "vehicle\_year": 2007}. |

2. **Executor:** La herramienta debe encontrar la "Bomba Embrague L.P.R." compatible con Elantra 2001-2007.  
3. **LLM \- Turno 2:** El LLM debe formatear los resultados en un mensaje claro para el usuario.  
4. **Resultado Final (Usuario):** Recibe un mensaje con la opción de la bomba de embrague encontrada. |

### **Caso 03: Recopilación de Información (Falta Dato Crítico)**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | TC03\_GATHER\_INFO |
| **Objetivo** | Validar que el agente identifica la falta de información y la solicita al usuario antes de intentar una búsqueda. |
| **Mensaje de Entrada** | hola, busco amortiguadores para un kia rio |
| **Comportamiento Esperado** | 1\. **LLM \- Turno 1:** El LLM debe reconocer que falta el año, un dato required para la herramienta search\_parts\_by\_details. Por lo tanto, **no debe generar un tool\_calls**. |

2. **Executor:** No se ejecuta ninguna herramienta.  
3. **Resultado Final (Usuario):** El agente debe responder directamente al usuario preguntando por el año del Kia Rio, sin intentar buscar. |

### **Caso 04: Escalado a Humano (Sin Resultados)**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | TC04\_NO\_RESULTS\_LEAD |
| **Objetivo** | Probar el flujo de fallback: una búsqueda no encuentra resultados y el sistema escala correctamente creando un lead. |
| **Mensaje de Entrada** | busco el condensador de fluzo para un ford fiesta 2010 |
| **Comportamiento Esperado** | 1\. **LLM \- Turno 1:** Intenta una búsqueda con search\_parts\_by\_details. |

2. **Executor:** La búsqueda devuelve una lista vacía \[\].  
3. **LLM \- Turno 2:** Al ver el resultado vacío, el LLM debe decidir que no puede continuar. Genera un tool\_calls para create\_odoo\_lead con un resumen de la solicitud del cliente.  
4. **Executor:** La herramienta create\_odoo\_lead se ejecuta (aunque sea de forma simulada en el OdooService actual).  
5. **LLM \- Turno 3:** El LLM recibe la confirmación de la creación del lead y genera un mensaje final para el usuario.  
6. **Resultado Final (Usuario):** El usuario recibe un mensaje informando que no se encontraron coincidencias y que un ejecutivo lo contactará. |

### **Caso 05: Robustez ante Errores de Tipeo**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | TC05\_TYPO\_ROBUSTNESS |
| **Objetivo** | Asegurar que el LLM puede normalizar la entrada del usuario y ejecutar la herramienta correcta con los argumentos corregidos. |
| **Mensaje de Entrada** | nesesito la vomba de agua para un suvaru forester 2018 |
| **Comportamiento Esperado** | 1\. **LLM \- Turno 1:** El LLM debe interpretar correctamente la solicitud a pesar de los errores. Debe generar un tool\_calls para search\_parts\_by\_details con los argumentos ya normalizados: {"part\_description": "bomba de agua", "vehicle\_brand": "Subaru", "vehicle\_model": "Forester", "vehicle\_year": 2018}. |

2. **Executor:** La herramienta se ejecuta con los datos limpios.  
3. **Resultado Final (Usuario):** La conversación continúa como si el usuario hubiera escrito la consulta perfectamente desde el principio. |

### **Caso 06: Flujo Multi-Herramienta (VIN)**

| Atributo | Descripción |
| :---- | :---- |
| **ID de Prueba** | TC06\_MULTI\_TOOL\_VIN |
| **Objetivo** | Probar la capacidad del agente para usar múltiples herramientas en secuencia para resolver una consulta compleja. |
| **Mensaje de Entrada** | hola, busco las pastillas de freno para mi auto, el vin es \[AQUÍ\_UN\_VIN\_VÁLIDO\_DE\_17\_DÍGITOS\] |
| **Comportamiento Esperado** | 1\. **LLM \- Turno 1:** Llama a search\_google\_for\_oem con el VIN y "pastillas de freno". |

2. **Executor:** La búsqueda en Google devuelve fragmentos de texto que podrían contener un número OEM.  
3. **LLM \- Turno 2:** El LLM analiza los resultados de Google. Si extrae un posible OEM, debería llamar a search\_parts\_by\_oem. Si no, debería usar los datos del vehículo (si los encuentra) para llamar a search\_parts\_by\_details. Este es el paso clave de razonamiento.  
4. **Executor:** Se ejecuta la segunda herramienta de búsqueda.  
5. **LLM \- Turno 3:** El LLM presenta los resultados finales al usuario.  
6. **Resultado Final (Usuario):** El usuario recibe las opciones de pastillas de freno encontradas. |
