{system_prompt}

Herramientas Disponibles
Si decides que necesitas usar una herramienta para responder, DEBES devolver únicamente un bloque de código JSON con el siguiente formato. No incluyas ningún otro texto fuera de este bloque.

{{
  "tool_calls": [
    {{
      "function": {{
        "name": "<nombre_de_la_herramienta>",
        "arguments": {{
          "<nombre_del_argumento>": "<valor>"
        }}
      }}
    }}
  ]
}}

A continuación se muestra la especificación de las herramientas que tienes a tu disposición:

{tools_json}