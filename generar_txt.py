# importa la librería del sistema operativo
import os

# --- CONFIGURACIÓN ---
# Directorio raíz del proyecto que quieres escanear. '.' significa el directorio actual.
DIRECTORIO_RAIZ = "."

# Nombre del archivo de salida donde se guardará todo el código.
ARCHIVO_SALIDA = "proyecto_completo.txt"

# Extensiones de archivo que quieres incluir en el resultado.
# Puedes agregar más, por ejemplo: ('.py', '.html', '.css', '.js')
EXTENSIONES_INCLUIDAS = (".py",)

# Directorios que quieres ignorar durante el escaneo.
# Es buena práctica excluir entornos virtuales, cachés y carpetas de git.
DIRECTORIOS_EXCLUIDOS = {"__pycache__", ".venv", ".git", "node_modules", ".idea"}
# --- FIN DE LA CONFIGURACIÓN ---


def generar_texto_del_proyecto():
    """
    Recorre el directorio del proyecto y consolida los archivos de código
    en un único archivo de texto.
    """
    print(f"Iniciando el escaneo del proyecto en: '{os.path.abspath(DIRECTORIO_RAIZ)}'")
    print(f"El resultado se guardará en: '{ARCHIVO_SALIDA}'")

    # Abrimos el archivo de salida en modo escritura ('w').
    # 'encoding='utf-8'' es importante para manejar caracteres especiales.
    with open(ARCHIVO_SALIDA, "w", encoding="utf-8") as archivo_final:
        # os.walk() es un generador que "camina" por el árbol de directorios.
        for raiz, dirs, archivos in os.walk(DIRECTORIO_RAIZ):

            # --- Excluir directorios no deseados ---
            # Modificamos la lista de directorios 'in-place' para que os.walk()
            # no entre en ellos.
            dirs[:] = [d for d in dirs if d not in DIRECTORIOS_EXCLUIDOS]

            # Iteramos sobre cada archivo encontrado en el directorio actual.
            for nombre_archivo in archivos:
                # Verificamos si el archivo tiene una de las extensiones deseadas.
                if nombre_archivo.endswith(EXTENSIONES_INCLUIDAS):

                    # Construimos la ruta completa del archivo.
                    ruta_completa = os.path.join(raiz, nombre_archivo)

                    print(f"Agregando archivo: {ruta_completa}")

                    # Escribimos el encabezado con la ruta del archivo.
                    # Usamos os.path.normpath para limpiar la ruta (ej. ./app -> app)
                    archivo_final.write(
                        f"--- INICIO: {os.path.normpath(ruta_completa)} ---\n\n"
                    )

                    try:
                        # Abrimos el archivo de código fuente en modo lectura ('r').
                        with open(
                            ruta_completa, "r", encoding="utf-8"
                        ) as archivo_codigo:
                            # Leemos todo el contenido y lo escribimos en el archivo final.
                            contenido = archivo_codigo.read()
                            archivo_final.write(contenido)

                    except Exception as e:
                        # Si hay un error al leer un archivo, lo registramos.
                        archivo_final.write(f"*** ERROR AL LEER ESTE ARCHIVO: {e} ***")

                    # Escribimos un pie de página para separar claramente los archivos.
                    archivo_final.write(
                        f"\n\n--- FIN: {os.path.normpath(ruta_completa)} ---\n\n"
                    )

    print("\n¡Proceso completado con éxito!")
    print(f"Tu proyecto ha sido consolidado en el archivo '{ARCHIVO_SALIDA}'.")


# --- Ejecutar la función principal ---
if __name__ == "__main__":
    generar_texto_del_proyecto()
