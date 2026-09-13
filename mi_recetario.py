from pathlib import Path
import platform
from os import system, environ, read, path
import sys
import termios, tty
import re
import shutil

# prompt_toolkit (OPCIONAL)
try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.document import Document
    from prompt_toolkit.enums import EditingMode
    from prompt_toolkit.filters import Condition
except Exception:
    PromptSession = None
    KeyBindings = None
    Document = None

ruta_recetas = Path.home() / "Recetas"
tecla_ok = re.compile(r"[A-Za-z0-9_-]")


# ── Terminal ──────────────────────────────────────────────────────────────────

# Limpia la consola según el sistema operativo (o deja líneas vacías si no hay terminal)
def limpiar_pantalla():
    if platform.system() == "Windows":
        system("cls")
    elif "TERM" in environ:
        system("clear")
    else:
        print("\n" * 10)

def finalizar_programa():
    print("\nSaliendo del programa ...")
    exit()

# Espera una sola tecla en "modo crudo": el programa se pausa hasta pulsar Enter.
# Ctrl+C aquí termina el programa directamente.
def esperar_enter():
    print("\nPresiona Enter para continuar ...", end='', flush=True)
    try:
        if platform.system() == "Windows":
            try:
                import msvcrt
                while True:
                    tecla = msvcrt.getch()
                    if tecla in [b'\r', b'\n']:
                        break
                    elif tecla == b'\x03':
                        raise KeyboardInterrupt
            except ImportError:
                input()
        else:
            if sys.stdin.isatty():
                fd = sys.stdin.fileno()
                old_settings = termios.tcgetattr(fd)
                try:
                    tty.setraw(fd)
                    while True:
                        tecla = sys.stdin.read(1)
                        if tecla in ['\r', '\n']:
                            break
                        elif tecla == '\x03':
                            raise KeyboardInterrupt
                finally:
                    termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
            else:
                input()
    except KeyboardInterrupt:
        finalizar_programa()

def esperar_limpiar():
    esperar_enter()
    limpiar_pantalla()

def error():
    limpiar_pantalla()
    print("Has ingresado algo inválido")
    esperar_limpiar()

# Configura VMIN/VTIME del terminal: con VMIN=0 una lectura devuelve lo que haya
# inmediatamente (sin bloquear). Se usa para capturar secuencias de teclas de flecha.
def set_read_mode(fd, vmin, vtime_ds):
    attrs = termios.tcgetattr(fd)
    attrs[6][termios.VMIN] = vmin
    attrs[6][termios.VTIME] = vtime_ds
    termios.tcsetattr(fd, termios.TCSADRAIN, attrs)


# ── Helpers de datos ──────────────────────────────────────────────────────────

# Devuelve los nombres de las carpetas de nivel superior: cada una es una categoría
def obtener_categorias():
    return [c.name for c in ruta_recetas.iterdir() if c.is_dir()]

# Devuelve las recetas (.txt) de una categoría y su contenido ya leído
def obtener_recetas(ruta_categoria):
    recetas, contenidos = [], []
    for archivo in ruta_categoria.iterdir():
        if archivo.is_file() and archivo.name.lower().endswith('.txt'):
            contenidos.append(archivo.read_text())
            recetas.append(archivo)
    return recetas, contenidos

# Cuenta todas las recetas .txt existentes recorriendo el sistema de archivos
def contar_recetas():
    total = 0
    for categoria in ruta_recetas.iterdir():
        if categoria.is_dir():
            total += sum(1 for archivo in categoria.iterdir()
                         if archivo.is_file() and archivo.name.lower().endswith('.txt'))
    return total

# Calcula, recorriendo el recetario: n.º de categorías, n.º de recetas y n.º de
# recetas con contenido. El resultado se usa para decorar las opciones del menú.
def estado_recetario():
    n_categorias = n_recetas = n_con_contenido = 0
    for categoria in ruta_recetas.iterdir():
        if not categoria.is_dir():
            continue
        n_categorias += 1
        for archivo in categoria.iterdir():
            if archivo.is_file() and archivo.name.lower().endswith('.txt'):
                n_recetas += 1
                if archivo.read_text().strip():
                    n_con_contenido += 1
    return n_categorias, n_recetas, n_con_contenido

def receta_existe(ruta_receta):
    return path.exists(ruta_receta)

def categoria_existe(nombre_categoria):
    carpeta = ruta_recetas / nombre_categoria
    return carpeta.exists() and carpeta.is_dir()


# ── Helpers de menú ───────────────────────────────────────────────────────────

def listar_categorias(categorias, etiqueta_salir):
    # Marca con "[Sin Recetas]" si la carpeta no contiene ningún archivo .txt
    for i, nombre in enumerate(categorias, start=1):
        sin_recetas = " [Sin Recetas]" if not any((ruta_recetas / nombre).glob("*.txt")) else ""
        print(f"{i}. {nombre}{sin_recetas}")
    print(f"{len(categorias)+1}. {etiqueta_salir}")

def listar_recetas(recetas, contenidos, etiqueta_salir):
    # Marca con "[Sin Contenido]" las recetas cuyo archivo está vacío
    for i, (receta, contenido) in enumerate(zip(recetas, contenidos), start=1):
        sin_contenido = " [Sin Contenido]" if contenido.strip() == "" else ""
        print(f"{i}. {receta.stem}{sin_contenido}")
    print(f"{len(recetas)+1}. {etiqueta_salir}")

def pedir_seleccion(prompt, n_opciones):
    """Devuelve un int (1-based) si la entrada es válida, o None si no lo es."""
    entrada = input(prompt)
    opciones = {str(i) for i in range(1, n_opciones + 2)}
    return int(entrada) if entrada in opciones else None


# ── Entrada de nombres ────────────────────────────────────────────────────────

# Captura el nombre tecla a tecla en "modo crudo" (sin usar input), con soporte de
# flechas y backspace. Esc cancela la captura y devuelve None.
def crear_nombre(nombre_categoria=""):
    print("Para volver presione \"Esc\"")
    print("Debe haber un nombre y ser nuevo")
    print("Solo puedes poner letras, sin tildes ni la ñ, números y guiones")
    if nombre_categoria:
        print(f"\n[Nombre de la receta de {nombre_categoria}]")
    else:
        print(f"\n[Crear categoría]")

    nombre = ""
    cursor = 0
    longitud_previa = 0

    # Vuelve a pintar la línea actual borrando el sobrante de la entrada anterior
    # y recolocando el cursor según su posición dentro del nombre
    def redibujar():
        nonlocal longitud_previa
        pad = max(0, longitud_previa - len(nombre))
        sys.stdout.write("\r" + nombre + " " * pad)
        sys.stdout.write("\b" * (len(nombre) + pad - cursor))
        sys.stdout.flush()
        longitud_previa = len(nombre) + pad

    try:
        if platform.system() == "Windows":
            import msvcrt
            while True:
                tecla = msvcrt.getch()
                if tecla == b'\x1b':
                    return None
                elif tecla == b'\x03':
                    raise KeyboardInterrupt
                elif tecla in (b'\r', b'\n'):
                    break
                elif tecla == b'\x08':
                    if cursor > 0:
                        nombre = nombre[:cursor - 1] + nombre[cursor:]
                        cursor -= 1
                        redibujar()
                elif tecla in (b'\x00', b'\xe0'):
                    tecla2 = msvcrt.getch()
                    if tecla2 == b'K' and cursor > 0:
                        cursor -= 1
                        redibujar()
                    elif tecla2 == b'M' and cursor < len(nombre):
                        cursor += 1
                        redibujar()
                else:
                    tecla = tecla.decode("utf-8", errors="ignore")
                    if tecla_ok.fullmatch(tecla):
                        nombre = nombre[:cursor] + tecla + nombre[cursor:]
                        cursor += 1
                        redibujar()
        else:
            if not sys.stdin.isatty():
                return input()

            fd = sys.stdin.fileno()
            old_settings = termios.tcgetattr(fd)
            try:
                tty.setraw(fd)
                while True:
                    tecla = read(fd, 1).decode("utf-8", errors="ignore")
                    if tecla == '\x03':
                        raise KeyboardInterrupt
                    elif tecla in ('\r', '\n'):
                        break
                    elif tecla in ('\x7f', '\b'):
                        if cursor > 0:
                            nombre = nombre[:cursor - 1] + nombre[cursor:]
                            cursor -= 1
                            redibujar()
                    elif tecla == '\x1b':
                        # Esc: leemos las teclas siguientes con una espera corta para
                        # decidir si es una cancelación o una flecha ([D izq / [C der)
                        try:
                            set_read_mode(fd, 0, 2)
                            resto = read(fd, 64)
                        finally:
                            set_read_mode(fd, 1, 0)
                        if not resto:
                            return None
                        if resto.startswith(b'[D') and cursor > 0:
                            cursor -= 1
                            redibujar()
                        elif resto.startswith(b'[C') and cursor < len(nombre):
                            cursor += 1
                            redibujar()
                    elif tecla_ok.fullmatch(tecla):
                        nombre = nombre[:cursor] + tecla + nombre[cursor:]
                        cursor += 1
                        redibujar()
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
    except KeyboardInterrupt:
        if nombre == "":
            finalizar_programa()
        else:
            print("\n\nSaliendo del programa ...")
            exit()

    return nombre


# ── Entrada de contenido (sin prompt_toolkit) ─────────────────────────────────

# Editor de contenido sin prompt_toolkit (modo crudo): se va tecleando línea a línea,
# "FIN" guarda el contenido y Esc (sin texto pendiente) sale sin guardar.
def crear_contenido_receta_multilinea(nombre_receta):
    TAB_SIZE = 4

    print("Recomendamos que salgas del programa e instales prompt_toolkit, sino sigue las instrucciones")
    print("Escribe el contenido. Enter = nueva línea | FIN = guardar | Esc = salir sin guardar")
    print(f"\n[Contenido de {nombre_receta}]")

    lineas = []
    linea_actual = ""
    # chunks guarda el ancho (en caracteres) de cada cosa escrita para que el backspace
    # borre por completo lo insertado, incluidos los tabs (4 espacios) de una sola pulsación
    chunks = []

    try:
        if platform.system() == "Windows":
            import msvcrt
            while True:
                tecla = msvcrt.getch()
                if tecla == b'\x03':
                    raise KeyboardInterrupt
                elif tecla == b'\x1b':
                    if msvcrt.kbhit():
                        msvcrt.getch()
                        continue
                    return None
                elif tecla in (b'\r', b'\n'):
                    if linea_actual.strip() == "FIN":
                        break
                    lineas.append(linea_actual)
                    sys.stdout.write("\r\n")
                    sys.stdout.flush()
                    linea_actual = ""
                    chunks.clear()
                elif tecla == b'\x08':
                    if chunks:
                        n = chunks.pop()
                        linea_actual = linea_actual[:-n]
                        sys.stdout.write("\b \b" * n)
                        sys.stdout.flush()
                elif tecla in (b'\x00', b'\xe0'):
                    msvcrt.getch()
                else:
                    ch = tecla.decode("utf-8", errors="ignore")
                    if not ch:
                        continue
                    if ch == "\t":
                        linea_actual += " " * TAB_SIZE
                        chunks.append(TAB_SIZE)
                        sys.stdout.write(" " * TAB_SIZE)
                    else:
                        linea_actual += ch
                        chunks.append(1)
                        sys.stdout.write(ch)
                    sys.stdout.flush()
        else:
            if not sys.stdin.isatty():
                return input()

            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            try:
                tty.setraw(fd)
                while True:
                    ch = read(fd, 1).decode("utf-8", errors="ignore")
                    if not ch:
                        continue
                    if ch == '\x03':
                        raise KeyboardInterrupt
                    elif ch == '\x1b':
                        try:
                            set_read_mode(fd, 0, 2)
                            resto = read(fd, 32)
                        finally:
                            set_read_mode(fd, 1, 0)
                        if not resto:
                            return None
                    elif ch in ('\r', '\n'):
                        if linea_actual.strip() == "FIN":
                            break
                        lineas.append(linea_actual)
                        sys.stdout.write("\r\n")
                        sys.stdout.flush()
                        linea_actual = ""
                        chunks.clear()
                    elif ch in ('\x7f', '\b'):
                        if chunks:
                            n = chunks.pop()
                            linea_actual = linea_actual[:-n]
                            sys.stdout.write("\b \b" * n)
                            sys.stdout.flush()
                    else:
                        if ch == "\t":
                            linea_actual += " " * TAB_SIZE
                            chunks.append(TAB_SIZE)
                            sys.stdout.write(" " * TAB_SIZE)
                        else:
                            linea_actual += ch
                            chunks.append(1)
                            sys.stdout.write(ch)
                        sys.stdout.flush()
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)

    except KeyboardInterrupt:
        ultima = linea_actual if linea_actual != "" else (lineas[-1] if lineas else "")
        if ultima.strip() == "":
            finalizar_programa()
        else:
            print("\n\nSaliendo del programa ...")
            exit()

    return "\n".join(lineas) + ("\n" if lineas else "")


# ── Entrada de contenido (con prompt_toolkit) ─────────────────────────────────

# Guarda (texto, cursor) del búfer en el historial para Undo/Redo. Si se deshace y
# luego se edita, se recortan las ramas de redo posteriores (hist_i).
def _push_state(history, hist_i, applying, buf):
    if applying:
        return history, hist_i
    text, pos = buf.text, buf.cursor_position
    if history and history[hist_i][0] == text and history[hist_i][1] == pos:
        return history, hist_i
    if hist_i < len(history) - 1:
        history = history[:hist_i + 1]
    history.append((text, pos))
    hist_i = len(history) - 1
    return history, hist_i

# Restaura en el búfer el texto y la posición de cursor de un estado guardado
def _apply_history_state(buf, history, hist_i):
    text, pos = history[hist_i]
    buf.document = Document(text, pos)

# Versión del editor de contenido con prompt_toolkit: añade historial, más atajos y
# edición multilínea. Es la que se usa por defecto cuando la librería está instalada.
def crear_contenido_receta_prompt_toolkit(nombre_receta):
    TAB_SIZE = 4
    kb = KeyBindings()
    buf = None

    # El historial de Undo/Redo comienza con el búfer vacío (texto="", cursor=0)
    history = [("", 0)]
    hist_i = 0
    applying = False

    @kb.add("enter")
    def _(event):
        event.app.exit(result=event.app.current_buffer.text)

    @kb.add("escape")
    def _(event):
        event.app.exit(result=None)

    @kb.add("tab")
    def _(event):
        event.app.current_buffer.insert_text(" " * TAB_SIZE)

    # Ctrl+K: elimina la línea completa en la que se encuentra el cursor
    @kb.add("c-k")
    def _(event):
        buf = event.app.current_buffer
        doc = buf.document
        start = doc.cursor_position - doc.cursor_position_col
        end = start + len(doc.current_line)
        buf.cursor_position = start
        buf.delete(count=end - start + 1)

    @kb.add("c-u")
    def _(event):
        event.app.current_buffer.document = Document("", 0)

    @kb.add("c-a")
    def _(event):
        event.app.current_buffer.cursor_position = 0

    @kb.add("c-e")
    def _(event):
        event.app.current_buffer.cursor_position = len(event.app.current_buffer.text)

    @kb.add("escape", "enter")
    def _(event):
        event.app.current_buffer.insert_text("\n")

    @kb.add("c-c")
    def _(event):
        raise KeyboardInterrupt

    # Captura Ctrl+D únicamente con el búfer vacío (para que no borre nada);
    # con texto escrito se conserva el comportamiento por defecto.
    @kb.add("c-d", filter=Condition(lambda: buf is not None and buf.text == ""), eager=True)
    def _(event):
        return

    # Ctrl+Z / Ctrl+R: deshacer/rehacer recorriendo el historial de estados
    @kb.add("c-z", eager=True)
    def _(event):
        nonlocal hist_i, applying
        buf = event.app.current_buffer
        if hist_i <= 0:
            return
        applying = True
        hist_i -= 1
        _apply_history_state(buf, history, hist_i)
        applying = False

    @kb.add("c-r", eager=True)
    def _(event):
        nonlocal hist_i, applying
        buf = event.app.current_buffer
        if hist_i >= len(history) - 1:
            return
        applying = True
        hist_i += 1
        _apply_history_state(buf, history, hist_i)
        applying = False

    print("Estos son los atajos de teclado principales del editor")
    print("Enter: Salir guardando, Esc: Salir sin guardar, Ctrl + K: Borrar una linea")
    print("Ctrl + U: Borrar todo, Ctrl + Z: Undo, Ctrl + R: Redo")
    print("Ctrl + A: Ir lo más arriba, Ctrl + E: Ir lo más abajo, (Alt o Esc) + Enter: Agrega una línea vacía extra")
    print("Ctrl + C: Terminar el programa, Uso de flechas")
    print("Tal vez por su cuenta descubra otros atajos de teclado")
    print(f"\n[Contenido de {nombre_receta}]")

    session = PromptSession(key_bindings=kb, editing_mode=EditingMode.VI)
    buf = session.default_buffer
    history, hist_i = _push_state(history, hist_i, applying, buf)

    def on_change(_):
        nonlocal history, hist_i, applying
        history, hist_i = _push_state(history, hist_i, applying, buf)

    buf.on_text_changed += on_change

    try:
        return session.prompt("", multiline=True)
    except KeyboardInterrupt:
        texto = buf.text
        ultima_linea = texto.split("\n")[-1] if texto is not None else ""
        if ultima_linea.strip() == "":
            print("Saliendo del programa ...")
            exit()
        else:
            finalizar_programa()

def crear_contenido_receta(nombre_receta):
    if PromptSession is None:
        return crear_contenido_receta_multilinea(nombre_receta)
    return crear_contenido_receta_prompt_toolkit(nombre_receta)


# ── Pantallas ─────────────────────────────────────────────────────────────────

def inicio():
    limpiar_pantalla()
    print("Bienvenido a mi recetario")
    print(f"Las recetas están en {ruta_recetas}")
    print(f"Nro. de recetas: {contar_recetas()}")
    esperar_limpiar()

# Pantalla "Leer receta": dos niveles de selección — categoría y receta. En cada
# vuelta se relee el disco para reflejar cambios hechos por otras opciones.
def leer_receta():
    limpiar_pantalla()
    while True:
        print("[Leer receta]")
        categorias = obtener_categorias()
        listar_categorias(categorias, "Salir de leer receta")
        seleccion = pedir_seleccion("\nSeleccione una categoría: ", len(categorias))
        limpiar_pantalla()

        if seleccion is None:
            error()
            continue
        if seleccion == len(categorias) + 1:
            break

        nombre_categoria = categorias[seleccion - 1]
        ruta_categoria = ruta_recetas / nombre_categoria

        while True:
            if not ruta_categoria.exists():
                print("Has ingresado una categoría que ya no existe")
                esperar_limpiar()
                break

            print(f"[Leer receta de {nombre_categoria}]")
            recetas, contenidos = obtener_recetas(ruta_categoria)
            listar_recetas(recetas, contenidos, f"Salir de Leer receta de {nombre_categoria}")
            seleccion_receta = pedir_seleccion("\nSeleccione una receta: ", len(recetas))
            limpiar_pantalla()

            if seleccion_receta is None:
                error()
                continue
            if seleccion_receta == len(recetas) + 1:
                break

            ruta_receta = recetas[seleccion_receta - 1]
            if not ruta_receta.exists():
                print("Has ingresado una receta que ya no existe")
                esperar_limpiar()
                continue

            contenido_receta = ruta_receta.read_text()
            if contenido_receta.strip() == "":
                print(f"[{ruta_receta.stem} no tiene contenido]")
            else:
                print(f"[Contenido de {ruta_receta.stem}]")
                print(contenido_receta, end='')
                if not contenido_receta.endswith('\n'):
                    print()
            esperar_limpiar()

# Pantalla "Crear receta": elige categoría, pide el nombre de la receta (debe ser
# nuevo) y, si pasa las validaciones, captura su contenido y lo guarda en .txt.
def crear_receta():
    limpiar_pantalla()
    while True:
        print("[Crear receta]")
        categorias = obtener_categorias()
        listar_categorias(categorias, "Salir de crear receta")
        seleccion = pedir_seleccion("\nSeleccione una categoría: ", len(categorias))
        limpiar_pantalla()

        if seleccion is None:
            error()
            continue
        if seleccion == len(categorias) + 1:
            break

        nombre_categoria = categorias[seleccion - 1]
        ruta_categoria = ruta_recetas / nombre_categoria

        while True:
            if not ruta_categoria.exists():
                print("Has ingresado una categoría que ya no existe")
                esperar_limpiar()
                break

            nombre_receta = crear_nombre(nombre_categoria)
            limpiar_pantalla()

            if nombre_receta is None:
                break
            elif not nombre_receta:
                print("No has ingresado un nombre de receta")
                esperar_limpiar()
            elif receta_existe(Path(ruta_categoria, f"{nombre_receta}.txt")):
                print("Has ingresado un nombre de receta que ya existe")
                esperar_limpiar()
            else:
                contenido_receta = crear_contenido_receta(nombre_receta)
                limpiar_pantalla()
                if contenido_receta is None:
                    break
                ruta_archivo = ruta_categoria / f"{nombre_receta}.txt"
                ruta_archivo.write_text(contenido_receta, encoding="utf-8")
                print("Receta creada con éxito")
                esperar_limpiar()
                break

# Pantalla "Crear categoría": pide el nombre y crea la carpeta correspondiente.
def crear_categoria():
    limpiar_pantalla()
    while True:
        nombre_categoria = crear_nombre()
        limpiar_pantalla()

        if nombre_categoria is None:
            break
        elif not nombre_categoria:
            print("No has ingresado un nombre de categoria")
            esperar_limpiar()
        elif categoria_existe(nombre_categoria):
            print("Has ingresado un nombre de categoria que ya existe")
            esperar_limpiar()
        else:
            (ruta_recetas / nombre_categoria).mkdir(parents=True, exist_ok=True)
            print("Categoría creada con éxito")
            esperar_limpiar()
            break

# Pantalla "Eliminar receta": borra físicamente del disco el archivo .txt elegido.
def eliminar_receta():
    limpiar_pantalla()
    while True:
        print("[Eliminar receta]")
        categorias = obtener_categorias()
        listar_categorias(categorias, "Salir de eliminar receta")
        seleccion = pedir_seleccion("\nSeleccione una categoría: ", len(categorias))
        limpiar_pantalla()

        if seleccion is None:
            error()
            continue
        if seleccion == len(categorias) + 1:
            break

        nombre_categoria = categorias[seleccion - 1]
        ruta_categoria = ruta_recetas / nombre_categoria

        while True:
            if not ruta_categoria.exists():
                print("Has ingresado una categoría que ya no existe")
                esperar_limpiar()
                break

            print(f"[Eliminar receta de {nombre_categoria}]")
            recetas, contenidos = obtener_recetas(ruta_categoria)
            listar_recetas(recetas, contenidos, f"Salir de Eliminar receta de {nombre_categoria}")
            seleccion_receta = pedir_seleccion("\nSeleccione una receta: ", len(recetas))
            limpiar_pantalla()

            if seleccion_receta is None:
                error()
                continue
            if seleccion_receta == len(recetas) + 1:
                break

            ruta_receta = recetas[seleccion_receta - 1]
            if not ruta_receta.exists():
                print("Has ingresado una receta que ya no existe")
                esperar_limpiar()
                continue

            ruta_receta.unlink()
            print("Receta eliminada con éxito")
            esperar_limpiar()

# Pantalla "Eliminar categoría": borra la carpeta completa junto con sus recetas.
def eliminar_categoria():
    limpiar_pantalla()
    while True:
        print("[Eliminar categoría]")
        categorias = obtener_categorias()
        listar_categorias(categorias, "Salir de eliminar categoría")
        seleccion = pedir_seleccion("\nSeleccione una categoría: ", len(categorias))
        limpiar_pantalla()

        if seleccion is None:
            error()
            continue
        if seleccion == len(categorias) + 1:
            break

        nombre_categoria = categorias[seleccion - 1]
        ruta_categoria = ruta_recetas / nombre_categoria

        if not ruta_categoria.exists():
            print("Has ingresado una categoría que ya no existe")
            esperar_limpiar()
            break

        shutil.rmtree(ruta_categoria)
        print("Categoría eliminada con éxito")
        esperar_limpiar()


# ── Punto de entrada ──────────────────────────────────────────────────────────

# Punto de entrada: muestra la bienvenida y entra en el bucle principal del menú.
# Las etiquetas de las opciones cambian dinámicamente (ej. "[No hay categorías]")
# según el estado actual del recetario.
def main():
    inicio()
    try:
        while True:
            n_categorias, n_recetas, n_con_contenido = estado_recetario()

            etiqueta_leer = "Leer receta"
            etiqueta_crear_receta = "Crear receta"
            etiqueta_eliminar_receta = "Eliminar receta"
            etiqueta_eliminar_categoria = "Eliminar categoría"

            if not n_con_contenido:
                etiqueta_leer = "Leer receta [No hay recetas con contenido]"
            if not n_categorias:
                etiqueta_crear_receta = "Crear receta [No hay categorías]"
            if not n_recetas:
                etiqueta_eliminar_receta = "Eliminar receta [No hay recetas]"
            if not n_categorias:
                etiqueta_eliminar_categoria = "Eliminar categoría [No hay categorías]"

            opcion = input(f"""[Opciones]
1. {etiqueta_leer}
2. {etiqueta_crear_receta}
3. Crear categoría
4. {etiqueta_eliminar_receta}
5. {etiqueta_eliminar_categoria}
6. Volver a la bienvenida
7. Finalizar programa
\nSeleccione una opción: """)
            match opcion:
                case "1": leer_receta()
                case "2": crear_receta()
                case "3": crear_categoria()
                case "4": eliminar_receta()
                case "5": eliminar_categoria()
                case "6": inicio()
                case "7": finalizar_programa()
                case _: error()
    except (KeyboardInterrupt, EOFError):
        print("\n\nSaliendo del programa ...")


if __name__ == "__main__":
    main()
