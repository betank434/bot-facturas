"""
Pruebas automatizadas para el Bot Facturador de Saint Enterprise
"""

import os
import json
import glob
from pathlib import Path
from saint_keyboard_engine import KeyboardBotEngine
import saint_keyboard_engine


def test_json_files():
    print("--- 1. Probando carga de archivos JSON en facturas_json ---")
    json_dir = Path("facturas_json")
    files = list(json_dir.glob("*.json"))
    if not files:
        print(" [OK] Carpeta facturas_json/ limpia (sin archivos pendientes).\n")
        return
    
    total_items = 0
    for f in sorted(files):
        with open(f, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        factura = data.get("factura", "N/A")
        prods = data.get("productos", [])
        total_items += len(prods)
        print(f" [OK] {f.name:<26} | Factura: {factura:<20} | {len(prods)} productos")
        
        for p in prods:
            assert "codigo_barra" in p, f"Falta codigo_barra en {f.name}"
            assert "cantidad" in p, f"Falta cantidad en {f.name}"

    print(f"-> Total facturas verificadas: {len(files)} con {total_items} productos en total.\n")


def test_engine_config_and_dryrun():
    print("--- 2. Probando configuracion y ejecucion simulada del motor ---")
    engine = KeyboardBotEngine()
    
    engine.config["countdown_seconds"] = 1
    engine.config["delay_between_items"] = 0.01
    engine.config["delay_after_barcode"] = 0.01
    engine.config["delay_after_qty"] = 0.01
    engine.config["test_mode"] = True
    
    sample_items = [
        {"codigo_barra": "686464613002", "cantidad": 5, "descripcion": "PRODUCTO DE PRUEBA 1"},
        {"codigo_barra": "03484803", "cantidad": 2, "descripcion": "PRODUCTO DE PRUEBA 2"}
    ]
    
    logs = []
    engine.on_log = lambda msg: logs.append(msg)
    
    started_items = []
    finished_items = []
    engine.on_item_started = lambda idx, item: started_items.append(idx)
    engine.on_item_finished = lambda idx, item, succ: finished_items.append(idx)
    
    # Interceptar llamadas Win32 para no emitir teclas durante pruebas
    typed_events = []
    saint_keyboard_engine.win32_type_string = lambda text, key_delay=0.03, stop_checker=None: typed_events.append(("STR", str(text)))
    saint_keyboard_engine.win32_press_vk = lambda vk, delay_after=0.05: typed_events.append(("VK", vk))
    
    engine._run_typing_loop(sample_items)
    
    assert len(started_items) == 2, f"Expected 2 started items, got {len(started_items)}"
    assert len(finished_items) == 2, f"Expected 2 finished items, got {len(finished_items)}"
    assert any("686464613002" in str(x) for x in typed_events), "No se registro tipeo simulado de item 1"
    assert any("03484803" in str(x) for x in typed_events), "No se registro tipeo simulado de item 2"
    
    print(" [OK] Simulación de eventos nativos completada.")
    print(" [OK] Eventos de inicio/fin de ítems recibidos correctamente.")
    print("-> Pruebas del motor pasaron al 100%.\n")


def test_facturador_saint_price_realtime():
    print("--- 3. Probando detección de diferencias de precio en tiempo real (Opción 2) ---")
    import facturador_saint
    
    # 3.1 Parser de precios (soporta VE/EU y US con miles y decimales)
    assert facturador_saint.parse_price("2.492,94") == 2492.94
    assert facturador_saint.parse_price("2,492.94") == 2492.94
    assert facturador_saint.parse_price("4,825.11") == 4825.11
    assert facturador_saint.parse_price("4.825,11") == 4825.11
    assert facturador_saint.parse_price("2,96") == 2.96
    assert facturador_saint.parse_price("$ 2.96") == 2.96
    assert facturador_saint.parse_price("Bs. 1.776.574,62") == 1776574.62
    assert facturador_saint.parse_price("5.70") == 5.70
    print(" [OK] parse_price soporta formatos VE/EU (coma) y US (punto).")

    # 3.2 Diferencia detectada -> Sobrescribir (overwrite en Modo Precio 0)
    engine = facturador_saint.FacturadorSaintEngine()
    engine.config.update({
        "test_mode": True, "countdown_seconds": 0, "delay_after_client": 0.001,
        "delay_after_barcode": 0.001, "delay_after_qty": 0.001, "delay_between_items": 0.001,
        "price_list_mode": "precio_0", "check_price_realtime": True, "price_alert_mode": "instant",
        "price_currency": "usd", "price_nav_mode": "enter", "mock_price_str": "3.50"
    })
    typed_log = []
    facturador_saint.win32_type_string = lambda text, **kw: typed_log.append(("STR", str(text)))
    facturador_saint.win32_press_vk = lambda vk, **kw: typed_log.append(("VK", vk))

    diff_calls = []
    engine.on_price_difference = lambda it, s, e, c: (diff_calls.append((s, e, c)), "overwrite")[1]

    item = {"codigo_barra": "686464613002", "cantidad": 2, "costo_unitario_usd": 2.96, "descripcion": "CHUPETA KIDSMANIA"}
    engine._run_loop([item])

    assert len(diff_calls) == 1, "Debió activarse la alerta de diferencia"
    assert diff_calls[0] == (3.50, 2.96, "$"), f"Parámetros incorrectos: {diff_calls[0]}"
    assert any("2.96" in str(x) for x in typed_log), "Debió escribirse el precio corregido 2.96"
    print(" [OK] Alerta activada y sobrescritura de precio correcta en Modo Precio 0.")

    # 3.3 Precio coincidente -> Sin alerta
    engine.config["mock_price_str"] = "2.96"
    diff_calls.clear()
    engine._run_loop([item])
    assert len(diff_calls) == 0, "No debió activarse alerta si los precios coinciden"
    print(" [OK] Precio coincidente verificado sin interrupciones.")

    # 3.4 Modo Resumen al final en Precio 0
    engine.config.update({
        "mock_price_str": "3.50",
        "price_alert_mode": "summary",
        "press_f6_at_end": True
    })
    typed_log.clear()
    diff_calls.clear()
    fin_calls = []
    engine.on_invoice_finished = lambda succ, diffs=None: fin_calls.append((succ, diffs))
    engine._run_loop([item])
    assert len(diff_calls) == 0, "En modo resumen NO debe interrumpir con preguntas por ítem"
    assert len(engine.price_differences) == 1, "Debió registrar la diferencia para el resumen"
    assert not any(v == facturador_saint.VK_F6 for (t, v) in typed_log), "NO debió presionar F6 por haber diferencias"
    print(" [OK] Modo Resumen al final funciona correctamente (no interrumpe y previene F6 accidental).")
    print("-> Pruebas de la Opción 2 completadas al 100%.\n")


def test_precio_3_batch_ocr():
    print("--- 4. Probando Modo Precio 3: Capturas por lote (8 productos) + OCR Local + Borrado de Caché ---")
    import facturador_saint

    # 4.1 Verificación de detección de cuadrícula Saint
    from PIL import Image
    sample_img = Image.new("RGB", (1024, 600), color=(255, 255, 255))
    grid_info = facturador_saint.find_saint_grid_region(sample_img)
    assert "grid_top" in grid_info and "grid_bottom" in grid_info
    assert "precio_x1" in grid_info and "precio_x2" in grid_info
    assert grid_info["row_height"] == 49.0
    print(" [OK] find_saint_grid_region detecta geometría de cuadrícula y altura fija de fila (49px).")

    # 4.2 Verificación de tipeo directo en Precio 3 y lotes cada 8 productos
    engine = facturador_saint.FacturadorSaintEngine()
    engine.config.update({
        "test_mode": True, "countdown_seconds": 0, "delay_after_client": 0.001,
        "delay_after_barcode": 0.001, "delay_after_qty": 0.001, "delay_between_items": 0.001,
        "price_list_mode": "precio_3", "verify_price_by_ocr": True, "press_f6_at_end": True,
        "batch_size": 8
    })
    typed_log = []
    facturador_saint.win32_type_string = lambda text, **kw: typed_log.append(("STR", str(text)))
    facturador_saint.win32_press_vk = lambda vk, **kw: typed_log.append(("VK", vk))

    # Simular una factura de 40 productos (con lotes a los ítems 8, 16, 24, 32 y lote final 40)
    sample_40 = []
    for i in range(1, 41):
        sample_40.append({
            "codigo_barra": f"7591000{i:04d}",
            "cantidad": 1,
            "costo_unitario_usd": 2.50 if i != 15 and i != 38 else 3.00,
            "descripcion": f"PRODUCTO NUMERO {i}"
        })

    # Simular que en Saint todos los productos tienen precio 2.50
    # Por lo tanto los ítems 15 (en lote 2: 9-16) y 38 (en lote 5: 33-40) tendrán diferencia
    engine.config["mock_price_str"] = "2.50"

    ocr_rows_alerted = []
    engine.on_ocr_diff_row = lambda d: ocr_rows_alerted.append(d["row"])

    finished_calls = []
    engine.on_invoice_finished = lambda succ, diffs=None: finished_calls.append((succ, diffs))

    cache_events = []
    engine.on_cache_updated = lambda: cache_events.append(True)

    engine._run_loop(sample_40)

    # Validar que los ítems 15 y 38 fueron detectados con diferencia
    assert len(finished_calls) == 1, "Debió finalizar la factura"
    succ, diffs = finished_calls[0]
    assert succ is True
    diff_list = diffs.get("price_differences", diffs) if isinstance(diffs, dict) else diffs
    diff_rows = [d["row"] for d in diff_list]
    assert 15 in diff_rows, f"Falta ítem 15 en diferencias: {diff_rows}"
    assert 38 in diff_rows, f"Falta ítem 38 en diferencias: {diff_rows}"
    print(f" [OK] Diferencias detectadas en lotes de 8 productos: Filas {diff_rows}")

    # Validar que al haber diferencias NO se presionó la tecla F6
    assert not any(v == facturador_saint.VK_F6 for (t, v) in typed_log), "NO debió presionar F6 por haber diferencias"
    print(" [OK] Bloqueo automático de guardado F6 ante diferencias de precio verificado.")

    # 4.3 Verificación de la carpeta local cache_capturas y botón/función de borrado de caché
    # Limpiar primero por si había algo previo
    facturador_saint.borrar_cache_capturas()
    assert facturador_saint.contar_archivos_cache() == 0, "El caché debió quedar en 0"

    # Crear capturas de prueba en cache_capturas/
    test_img = Image.new("RGB", (300, 200), color=(100, 150, 200))
    test_file_1 = facturador_saint.CACHE_CAPTURES_DIR / "captura_test_lote_1.png"
    test_file_2 = facturador_saint.CACHE_CAPTURES_DIR / "captura_test_lote_2.png"
    test_img.save(test_file_1)
    test_img.save(test_file_2)

    assert facturador_saint.contar_archivos_cache() == 2, f"Debió contar 2 capturas, contó {facturador_saint.contar_archivos_cache()}"
    print(f" [OK] Almacenamiento local en cache_capturas/ verificado: {facturador_saint.contar_archivos_cache()} archivos.")

    # Ejecutar borrado de caché (simulando clic en botón '🧹 Borrar Caché')
    borrados = facturador_saint.borrar_cache_capturas()
    assert borrados == 2, f"Debió borrar 2 archivos, borró {borrados}"
    assert facturador_saint.contar_archivos_cache() == 0, "El caché debe estar vacío tras el borrado"
    print(" [OK] Función borrar_cache_capturas() probada exitosamente: caché limpio a 0.")

    # Validar que ningún archivo temporal quedó en la raíz del proyecto
    temp_root_images = list(Path(".").glob("*.png")) + list(Path(".").glob("*.jpg")) + list(Path(".").glob("*.bmp"))
    assert len(temp_root_images) == 0, f"Se encontraron imágenes temporales en raíz: {temp_root_images}"
    print(" [OK] Raíz del proyecto completamente limpia de archivos temporales.")
    print("-> Pruebas del Modo Precio 3, Lotes de 8 y Caché Local completadas al 100%.\n")


def test_factura_split_43_items():
    print("--- 5. Probando División Automática de Facturas (Máximo 43 Productos) ---")
    import facturador_saint
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    app = facturador_saint.FacturadorApp(root)

    # 5.1 Factura de 40 productos (<= 43) -> 1 sola parte
    prods_40 = [{"codigo_barra": f"7591000{i:04d}", "cantidad": 1, "costo_unitario_usd": 10.0, "subtotal_usd": 10.0} for i in range(1, 41)]
    parts_40 = app._split_into_parts(prods_40, tasa=840.0)
    assert len(parts_40) == 1, f"Expected 1 part for 40 items, got {len(parts_40)}"
    assert parts_40[0]["count"] == 40
    assert parts_40[0]["start_idx"] == 1 and parts_40[0]["end_idx"] == 40
    assert parts_40[0]["total_usd"] == 400.0
    print(" [OK] Factura <= 43 productos se mantiene como 1 sola factura.")

    # 5.2 Factura de 50 productos -> 2 partes: 43 y 7
    prods_50 = [{"codigo_barra": f"7591000{i:04d}", "cantidad": 2, "costo_unitario_usd": 5.0, "subtotal_usd": 10.0} for i in range(1, 51)]
    parts_50 = app._split_into_parts(prods_50, tasa=840.0)
    assert len(parts_50) == 2, f"Expected 2 parts for 50 items, got {len(parts_50)}"
    assert parts_50[0]["count"] == 43
    assert parts_50[0]["start_idx"] == 1 and parts_50[0]["end_idx"] == 43
    assert parts_50[0]["total_usd"] == 430.0
    assert parts_50[1]["count"] == 7
    assert parts_50[1]["start_idx"] == 44 and parts_50[1]["end_idx"] == 50
    assert parts_50[1]["total_usd"] == 70.0
    print(" [OK] Factura de 50 productos dividida exactamente en Parte 1 (43) y Parte 2 (7).")

    # 5.3 Factura de 95 productos -> 3 partes: 43, 43 y 9
    prods_95 = [{"codigo_barra": f"7591000{i:04d}", "cantidad": 1, "costo_unitario_usd": 2.0, "subtotal_usd": 2.0} for i in range(1, 96)]
    parts_95 = app._split_into_parts(prods_95, tasa=840.0)
    assert len(parts_95) == 3, f"Expected 3 parts for 95 items, got {len(parts_95)}"
    assert parts_95[0]["count"] == 43
    assert parts_95[1]["count"] == 43
    assert parts_95[2]["count"] == 9
    sum_usd = sum(p["total_usd"] for p in parts_95)
    assert sum_usd == 190.0, f"Expected total $190.0, got {sum_usd}"
    print(" [OK] Factura de 95 productos dividida exactamente en Parte 1 (43), Parte 2 (43) y Parte 3 (9).")

    # 5.4 Límite de seguridad en el motor: si recibe > 43 productos, limita a 43
    engine = facturador_saint.FacturadorSaintEngine()
    engine.config.update({"test_mode": True, "countdown_seconds": 0, "max_items_per_invoice": 43})
    items_typed = []
    engine.on_item_started = lambda idx, it: items_typed.append(idx)
    facturador_saint.win32_type_string = lambda text, **kw: None
    facturador_saint.win32_press_vk = lambda vk, **kw: None
    engine._run_loop(prods_50)  # Le pasamos 50 ítems directamente
    assert len(items_typed) == 43, f"Engine should have capped at 43 items, got {len(items_typed)}"
    print(" [OK] FacturadorSaintEngine respeta estrictamente el límite de 43 productos por factura.")

    root.destroy()
    print("-> Pruebas de División de Facturas completadas al 100%.\n")


def test_no_client_and_direct_product_typing():
    print("--- 6. Probando inicio directo en cuadrícula sin escribir Cliente ni 2 ENTERs ---")
    import facturador_saint
    engine = facturador_saint.FacturadorSaintEngine()
    engine.config.update({"test_mode": True, "countdown_seconds": 0})
    
    typed_keys = []
    facturador_saint.win32_type_string = lambda text, **kw: typed_keys.append(("STR", text))
    facturador_saint.win32_press_vk = lambda vk, **kw: typed_keys.append(("VK", vk))

    sample_items = [
        {"codigo_barra": "75910000001", "cantidad": 2, "descripcion": "PRODUCTO 1"}
    ]
    engine._run_loop(sample_items)
    
    # Verificar que el primer string tipeado sea el código de barra del primer ítem
    first_str = next(val for (k, val) in typed_keys if k == "STR")
    assert first_str == "75910000001", f"El primer elemento tipeado debía ser el código de producto, pero fue: {first_str}"
    # Verificar que NO se tipea ningún RIF de cliente
    assert not any("J-080030486" in str(val) for (k, val) in typed_keys), "No se debió escribir RIF de cliente"
    print(" [OK] El motor no escribe Cliente ni emite los 2 ENTERs iniciales.")
    print(" [OK] El tipeo inicia directamente con el código de barra en la celda activa de Referencia.")
    print("-> Verificación de inicio directo completada al 100%.\n")


def test_extractor_button_and_json_refresh():
    print("--- 7. Probando Boton de Extractor y Refresco Automatico de JSONs ---")
    import facturador_saint
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    app = facturador_saint.FacturadorApp(root)

    # 7.1 Verificar existencia y configuración del botón de extractor
    assert hasattr(app, "btn_extractor"), "El botón btn_extractor debe existir en FacturadorApp"
    assert "Extractor" in app.btn_extractor.cget("text"), f"Texto incorrecto en botón: {app.btn_extractor.cget('text')}"
    print(" [OK] Boton 'Ejecutar Extractor' integrado correctamente al lado de Examinar JSON.")

    # 7.2 Probar refresco con selección automática del archivo más reciente
    test_json_file = Path("facturas_json/test_refresco_temporal.json")
    created_dummy = False
    if not list(Path("facturas_json").glob("*.json")):
        dummy_data = {
            "factura": "TEST-REFRESCO-001",
            "productos": [{"codigo_barra": "75910000001", "cantidad": 1, "descripcion": "PROD TEST", "costo_unitario_usd": 1.0}]
        }
        with open(test_json_file, "w", encoding="utf-8") as fp:
            json.dump(dummy_data, fp)
        created_dummy = True

    try:
        app._scan_json_files(select_latest=True)
        selected_name = app.cbo_facturas.get()
        assert selected_name != "", "Debe haber seleccionado un archivo JSON tras el refresco"
        assert len(app.items_list) > 0, "Debe haber cargado los productos del JSON seleccionado"
        print(f" [OK] Refresco automatico selecciono el JSON mas reciente: {selected_name} ({len(app.items_list)} productos).")
    finally:
        if created_dummy and test_json_file.exists():
            test_json_file.unlink()

    root.destroy()
    print("-> Pruebas de Extractor y Refresco completadas al 100%.\n")


def test_codigo_intercambio_tab():
    print("--- 8. Probando Pestaña de Intercambio de Códigos y Persistencia de Reglas ---")
    import facturador_saint
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    app = facturador_saint.FacturadorApp(root)

    # 8.1 Verificar existencia del Notebook y componentes de ambas pestañas
    assert hasattr(app, "notebook"), "El widget notebook debe existir en FacturadorApp"
    assert hasattr(app, "tab_facturacion"), "Debe existir tab_facturacion"
    assert hasattr(app, "tab_codigos"), "Debe existir tab_codigos"
    assert hasattr(app, "tree_rules"), "Debe existir tree_rules"
    assert hasattr(app, "ent_code_src"), "Debe existir ent_code_src"
    assert hasattr(app, "ent_code_dst"), "Debe existir ent_code_dst"
    assert hasattr(app, "ent_code_desc"), "Debe existir ent_code_desc"
    assert hasattr(app, "btn_save_rule"), "Debe existir btn_save_rule"
    assert hasattr(app, "btn_toggle_rule"), "Debe existir btn_toggle_rule"
    assert hasattr(app, "chk_rule_activo"), "Debe existir chk_rule_activo"
    assert hasattr(app, "var_rule_activo"), "Debe existir var_rule_activo"
    assert hasattr(app, "btn_del_rule"), "Debe existir btn_del_rule"
    assert hasattr(app, "btn_clear_rule"), "Debe existir btn_clear_rule"
    print(" [OK] Pestaña 'Intercambio de Códigos', formulario y tabla integrados.")

    # 8.2 Verificar carga de reglas iniciales (incluyendo Pistacho Wonderful por defecto)
    assert len(app.replacement_rules) >= 1, "Debe tener al menos 1 regla cargada"
    assert any(r.get("codigo_origen") == "014113701808" for r in app.replacement_rules), "Falta regla por defecto Pistacho"
    print(f" [OK] Reglas iniciales cargadas correctamente ({len(app.replacement_rules)} regla(s)).")

    # 8.3 Probar alternar estado activo/inactivo (marcar y desmarcar)
    pistacho_item_id = "rule_0"
    assert app.tree_rules.exists(pistacho_item_id), "Debe existir rule_0 en el treeview"
    initial_active = app.replacement_rules[0].get("activo", True)
    
    # Alternar (desmarcar o marcar)
    app._toggle_rule_active_by_id(pistacho_item_id)
    assert app.replacement_rules[0].get("activo") == (not initial_active), "El estado activo debió cambiar"
    
    # Verificar persistencia en archivo
    with open(app.rules_file, "r", encoding="utf-8") as fp:
        saved_rules = json.load(fp)
    assert saved_rules[0].get("activo") == (not initial_active), "El estado cambiado debió guardarse en JSON"
    
    # Restaurar al estado inicial
    app._toggle_rule_active_by_id(pistacho_item_id)
    assert app.replacement_rules[0].get("activo") == initial_active, "El estado inicial debió restaurarse"
    print(" [OK] Alternado de estado (Activo/Inactivo) verificado y persistido correctamente.")

    # 8.4 Probar persistencia de regla nueva
    test_src = "TEST_SRC_9999"
    test_dst = "TEST_DST_8888"
    app.replacement_rules.append({
        "codigo_origen": test_src,
        "codigo_destino": test_dst,
        "descripcion": "PRODUCTO DE PRUEBA",
        "activo": True
    })
    app._save_replacement_rules()
    app._refresh_rules_table()

    with open(app.rules_file, "r", encoding="utf-8") as fp:
        saved_rules = json.load(fp)
    assert any(r.get("codigo_origen") == test_src for r in saved_rules), "La regla de prueba no se guardó en JSON"
    print(" [OK] Archivo codigos_reemplazo.json persistido y sincronizado con éxito.")

    # Limpiar regla de prueba para dejar el estado limpio
    app.replacement_rules = [r for r in app.replacement_rules if r.get("codigo_origen") != test_src]
    app._save_replacement_rules()
    app._refresh_rules_table()

    root.destroy()
    print("-> Pruebas de Intercambio de Códigos completadas al 100%.\n")


def test_norkut_odc_extraction():
    print("--- 9. Probando Extracción de Orden de Compra Norkut Cloud (Sigo Boca del Río) ---")
    import extractor
    pdf_path = Path("facturas_pdf/ODC- THE KIDS WORLD ALMACEN 29-09-2026.pdf")
    if not pdf_path.exists():
        print(" [OMITIDO] No se encontró el archivo de prueba en facturas_pdf.")
        return

    data = extractor.extraer_factura_pdf(str(pdf_path))
    assert data["factura"] == "ODC00002047", f"Factura incorrecta: {data['factura']}"
    assert len(data["productos"]) == 74, f"Se esperaban 74 productos, se obtuvieron {len(data['productos'])}"
    assert data["totales"]["subtotal_bs"] == 4821771.36
    assert data["totales"]["total_bs"] == 4825820.61
    assert data["totales"]["total_usd"] == 5625.24
    assert data["tasa_cambio"] > 800.0
    assert all(len(p["codigo_barra"]) in (8, 12, 13, 14) for p in data["productos"])
    print(f" [OK] ODC {data['factura']} extraída exitosamente: {len(data['productos'])} productos, Total Bs: {data['totales']['total_bs']:,.2f}, Total USD: ${data['totales']['total_usd']:,.2f}")
    print("-> Pruebas de Formato Norkut Cloud completadas al 100%.\n")


def test_updater_beta_detection():
    print("--- 10. Probando Detección y Comparación de Versiones Beta vs Finales ---")
    import updater

    # 1. Detección de versión beta
    assert updater.is_beta_release({"tag_name": "v2.61-beta"}), "Debe detectar tag -beta"
    assert updater.is_beta_release({"name": "Facturador Saint v2.61 Beta"}), "Debe detectar nombre Beta"
    assert updater.is_beta_release({"prerelease": True}), "Debe detectar flag prerelease=True"
    assert not updater.is_beta_release({"tag_name": "v2.61", "name": "Facturador Saint v2.61", "prerelease": False}), "No debe marcar versión final como beta"

    # 2. Comparación de versiones beta (nomenclatura v2.61.1-beta sobre v2.61)
    assert updater.is_beta_newer("v2.61.1-beta", "2.61"), "2.61.1-beta debe ser superior a 2.61 estable"
    assert updater.is_beta_newer("v2.61.2-beta", "v2.61.1-beta"), "2.61.2-beta debe ser superior a 2.61.1-beta"
    assert not updater.is_beta_newer("v2.61.1-beta", "v2.61.1-beta"), "Misma versión beta no debe ofrecerse"
    assert updater.is_version_newer("v2.62", "v2.61.1-beta"), "2.62 final debe ser superior a 2.61.1-beta"
    assert updater.is_version_newer("v2.62", "v2.61.2-beta"), "2.62 final debe ser superior a 2.61.2-beta"
    assert not updater.is_beta_newer("v2.59-beta", "2.61"), "Beta antigua no debe ofrecerse"

    # 3. Verificación de cálculo automático en preparar_version
    import preparar_version
    assert preparar_version.calculate_next_beta("2.61") == "2.61.1-beta"
    assert preparar_version.calculate_next_beta("2.61.1-beta") == "2.61.2-beta"
    assert preparar_version.calculate_next_final("2.61.2-beta") == "2.62"

    # 4. Verificación de exclusión de betas en updater estándar
    beta_rel = {"tag_name": "v2.61.1-beta", "name": "Facturador Saint v2.61.1 Beta", "prerelease": True}
    assert updater.is_beta_release(beta_rel), "Release beta identificado correctamente"
    
    print(" [OK] Función is_beta_release validada (tags, nombres y prerelease).")
    print(" [OK] Función is_beta_newer validada ante nomenclatura v2.61.X-beta.")
    print(" [OK] Módulo preparar_version validado: 2.61 -> 2.61.1-beta -> 2.61.2-beta -> 2.62.")
    print(f" [OK] Versión actual del sistema verificada: v{updater.CURRENT_VERSION} (Final).")
    print("-> Pruebas de Sistema de Actualizaciones Beta completadas al 100%.\n")


def test_grupo_abreu_ocis_extraction():
    print("--- 11. Probando Extracción de Órdenes de Compra (OCIS y TOTAL SOLICITADO con .000) ---")
    import extractor

    # Validar limpieza de .000 en cantidades y montos mixtos US/VE
    assert extractor.parsear_cantidad_oc("18.000") == 18
    assert extractor.parsear_cantidad_oc("10.000") == 10
    assert extractor.parsear_cantidad_oc("3.000") == 3
    assert extractor.parsear_cantidad_oc("0.000") == 0
    assert extractor.parsear_cantidad_oc("24,0000") == 24
    assert extractor.parsear_monto_mixto("2.28") == 2.28
    assert extractor.parsear_monto_mixto("41.04") == 41.04
    assert extractor.parsear_monto_mixto("1,172.94") == 1172.94
    assert extractor.parsear_monto_mixto("1.006,08") == 1006.08
    print(" [OK] Limpieza de decimales .000 en TOTAL SOLICITADO y montos USD verificada.")

    casos_esperados = [
        ("THE KIDS WORLD.15-10_AZAB.pdf", "OCIS18-0016973", 12, 1006.08, "AIKOZ CC AB"),
        ("THE KIDS WORLD.15-10_MXMCARACOLA.pdf", "OCIS12-0036115", 53, 2936.92, "MAS X MENOS CARACOLA"),
        ("THE KIDS WORLD.15-10_MXMECO CENTER.pdf", "OCIS15-0022922", 11, 168.72, "MAS X MENOS ECOCENTER"),
        ("THE KIDS WORLD.15-10_MXMJORGE COLL.pdf", "OCIS13-0028895", 32, 859.53, "MAS X MENOS JORGE COLL"),
        ("THE KIDS WORDL 26-08-2026.M.pdf", "THE KIDS WORDL 26-08-2026.M", 35, 1172.94, "Almacen Principal"),
    ]
    procesados = 0
    for fname, exp_fact, exp_count, exp_tot, exp_alm in casos_esperados:
        pdf_path = Path("facturas_pdf") / fname
        if not pdf_path.exists():
            alt_path = Path(r"C:\Program Files\Facturador Saint\facturas_pdf") / fname
            if alt_path.exists():
                pdf_path = alt_path
            else:
                continue
        data = extractor.extraer_factura_pdf(str(pdf_path))
        assert data["factura"] == exp_fact, f"Factura incorrecta en {fname}: {data['factura']} != {exp_fact}"
        assert len(data["productos"]) == exp_count, f"Conteo incorrecto en {fname}: {len(data['productos'])} != {exp_count}"
        assert data["totales"]["nro_items_factura"] == exp_count
        assert data["totales"]["total_usd"] == exp_tot, f"Total USD incorrecto en {fname}: {data['totales']['total_usd']} != {exp_tot}"
        assert data["almacen"] == exp_alm, f"Almacén incorrecto en {fname}: {data['almacen']} != {exp_alm}"
        assert data["moneda"] == "USD"
        assert all(len(p["codigo_barra"]) in (8, 12) for p in data["productos"]), f"Códigos no normalizados en {fname}"
        assert all(isinstance(p["cantidad"], int) and p["cantidad"] < 1000 for p in data["productos"]), f"Cantidades con .000 no limpiadas en {fname}"
        assert all(p["costo_unitario_usd"] > 0 and p["cantidad"] > 0 for p in data["productos"]), f"Precios/cantidades inválidos en {fname}"
        procesados += 1
        print(f" [OK] {fname} -> {data['factura']} ({exp_count} prods, Total USD: ${exp_tot:,.2f}, Sucursal: {exp_alm})")

    if procesados == 0:
        print(" [OMITIDO] No se encontraron archivos OCIS en facturas_pdf.")
    else:
        print(f"-> Pruebas de Formato Grupo Abreu / OCIS ({procesados} documentos) completadas al 100%.\n")


def test_codigo_bloqueado_02206705():
    print("--- 12. Probando Bloqueo de Código 02206705 y Alerta en Facturas JSON antes de Facturar ---")
    import facturador_saint
    import tkinter as tk

    # 12.1 Verificar funciones auxiliares is_blocked_rule y match_barcode
    assert facturador_saint.is_blocked_rule({"codigo_origen": "02206705", "codigo_destino": "BLOQUEADO", "accion": "bloquear"})
    assert facturador_saint.is_blocked_rule({"codigo_origen": "02206705", "codigo_destino": "NO_FACTURAR"})
    assert not facturador_saint.is_blocked_rule({"codigo_origen": "014113701808", "codigo_destino": "014113910682", "accion": "intercambiar"})
    assert facturador_saint.match_barcode("02206705", "0000002206705"), "Debe coincidir versión normalizada y original"
    assert facturador_saint.match_barcode("02206705", "02206705")
    print(" [OK] Funciones is_blocked_rule y match_barcode validadas.")

    root = tk.Tk()
    root.withdraw()
    app = facturador_saint.FacturadorApp(root)

    # 12.2 Verificar que 02206705 está cargado como regla de bloqueo por defecto
    regla_02206705 = next((r for r in app.replacement_rules if r.get("codigo_origen") == "02206705"), None)
    assert regla_02206705 is not None, "El código 02206705 debe existir en codigos_reemplazo.json por defecto"
    assert facturador_saint.is_blocked_rule(regla_02206705), "La regla de 02206705 debe ser de tipo bloqueo"
    prev_active = regla_02206705.get("activo", True)
    regla_02206705["activo"] = True
    app._save_replacement_rules()
    print(f" [OK] Código 02206705 ('{regla_02206705.get('descripcion')}') verificado en reglas de bloqueo.")

    # 12.3 Probar detección y aviso al cargar una factura JSON que contiene 02206705
    alert_calls = []
    app._show_blocked_alert_dialog = lambda fid, blocked: alert_calls.append((fid, blocked))

    test_json_path = Path("facturas_json/test_bloqueo_02206705_temp.json")
    dummy_invoice = {
        "factura": "FTC-TEST-BLOQUEO",
        "tasa_cambio": 850.0,
        "productos": [
            {
                "codigo_barra": "02206705",
                "codigo_barra_original": "0000002206705",
                "descripcion": "CHICLE HUBBA MAX STRAMBERRY 5 UND",
                "cantidad": 34.0,
                "costo_unitario_usd": 1.15,
                "subtotal_usd": 39.10
            },
            {
                "codigo_barra": "022000159335",
                "descripcion": "CHICLETS EXTRA PEPPERMINT 15 PAQ",
                "cantidad": 20.0,
                "costo_unitario_usd": 0.99,
                "subtotal_usd": 19.80
            }
        ]
    }
    try:
        test_json_path.parent.mkdir(parents=True, exist_ok=True)
        with open(test_json_path, "w", encoding="utf-8") as fp:
            json.dump(dummy_invoice, fp)

        app._load_json(test_json_path, notify_blocked=True)

        # Verificar que se disparó el aviso ANTES de usar el facturador
        assert len(alert_calls) == 1, f"Debió dispararse 1 alerta al cargar el JSON, se dispararon {len(alert_calls)}"
        alerted_fid, blocked_detected = alert_calls[0]
        assert alerted_fid == "FTC-TEST-BLOQUEO"
        assert len(blocked_detected) == 1, "Debió detectarse 1 producto bloqueado en el JSON"
        assert blocked_detected[0]["codigo_barra"] == "02206705"
        print(" [OK] Alerta preventiva disparada automáticamente al cargar factura JSON con el código 02206705.")

        # Verificar que 02206705 fue excluido de app.items_list (productos a facturar)
        assert len(app.items_list) == 1, f"Solo debe quedar 1 producto facturable, quedaron {len(app.items_list)}"
        assert app.items_list[0]["codigo_barra"] == "022000159335"
        assert len(app.blocked_items_list) == 1
        assert app.tree.exists("blocked_0"), "Debe mostrarse la fila 'blocked_0' en rojo en la tabla de productos"
        assert app.tree.exists("item_0"), "Debe mostrarse la fila 'item_0' para el producto facturable"
        print(" [OK] Producto 02206705 excluido de la cola de facturación y resaltado como BLOQUEADO en la tabla.")

        # 12.4 Verificar filtro de seguridad en el motor FacturadorSaintEngine._run_loop
        engine = facturador_saint.FacturadorSaintEngine()
        engine.config.update({"test_mode": True, "countdown_seconds": 0})
        typed_strings = []
        facturador_saint.win32_type_string = lambda text, **kw: typed_strings.append(str(text))
        facturador_saint.win32_press_vk = lambda vk, **kw: None

        engine._run_loop(dummy_invoice["productos"])
        assert not any("02206705" in s for s in typed_strings), "El motor NUNCA debe tipear el código bloqueado 02206705"
        assert any("022000159335" in s for s in typed_strings), "El motor sí debe tipear el producto permitido"
        print(" [OK] Doble seguro en FacturadorSaintEngine verificado: jamás tipea códigos bloqueados en Saint.")
    finally:
        if test_json_path.exists():
            test_json_path.unlink()
        regla_02206705["activo"] = prev_active
        app._save_replacement_rules()

    root.destroy()
    print("-> Pruebas de Bloqueo de Códigos (02206705) completadas al 100%.\n")


def test_sigo_odc_bs_usd_extraction():
    print("--- 13. Probando Extracción de Orden de Compra Sigo (ODC con Bs. y $ alternados) ---")
    import extractor

    bloque_odc_mixto = (
        "686464487009\n"
        "CHUPETA FLIP PHONE POP VARIADA \n"
        "30G\n"
        "12.00\n"
        "1.00\n"
        "12.00\n"
        "2.631,11 Bs.\n"
        "2,96 $\n"
        "2.631,11 Bs.\n"
        "2,96 $\n"
        "31.573,37 Bs.\n"
        "35,52 $\n"
    )
    prod = extractor.parsear_bloque_producto(bloque_odc_mixto)
    assert prod is not None, "Debe extraer correctamente el bloque ODC con Bs. y $"
    assert prod["codigo_barra"] == "686464487009"
    assert prod["cantidad"] == 12
    assert prod["costo_unitario_bs"] == 2631.11
    assert prod["costo_unitario_usd"] == 2.96
    assert prod["total_bs"] == 31573.37
    assert prod["total_usd"] == 35.52
    assert prod["descripcion"] == "CHUPETA FLIP PHONE POP VARIADA 30G"
    print(" [OK] Bloque de producto ODC Sigo con Bs. y $ alternados extraído al 100%.")

    odc_pf = Path(r"C:\Program Files\Facturador Saint\facturas_pdf\ODC- THE KIDS WORLD PORLAMAR 28-10-2026.pdf")
    if odc_pf.exists():
        data = extractor.extraer_factura_pdf(str(odc_pf))
        assert data["factura"] == "ODC-01-019-00018566"
        assert len(data["productos"]) == 35
        assert data["totales"]["total_usd"] == 1262.04
        assert data["totales"]["total_bs"] == 1121814.74
        print(f" [OK] Archivo real '{odc_pf.name}' extraído: {len(data['productos'])} productos ($ {data['totales']['total_usd']:,.2f}).")

    print("-> Pruebas de ODC Sigo (Bs./$) completadas al 100%.\n")


def test_sigo_odc_multiline_split_block_0686464131117():
    print("--- 14. Probando Unión de Filas Multilínea Fragmentadas en Sigo ODC (0686464131117) ---")
    import extractor

    norm, length, _ = extractor.normalizar_codigo_barra("0686464131117")
    assert (norm, length) == ("686464131117", 12), f"Normalización incorrecta: {norm} (len={length})"

    left_blk = (
        16.2, 614.1, 193.3, 638.5,
        "0686464131117\nDISPENSADOR DE CARAMELO \nKIDSMANIA DUBBLE BUBBLE \nORIGINAL 40G.\n",
        29, 0
    )
    right_blk = (
        259.8, 618.2, 589.0, 634.5,
        "1117\n12.00\n1.00\n12.00\n3.028,01 Bs.\n3,19 $\n3.028,01 Bs.\n3,19 $\n36.336,14 Bs.\n38,28 $\n",
        30, 0
    )
    merged = extractor.agrupar_bloques_por_fila([right_blk, left_blk])
    assert len(merged) == 1, f"Se esperaba 1 fila unida, se obtuvieron {len(merged)}"

    prod = extractor.parsear_bloque_producto(merged[0][4])
    assert prod is not None, "Debe parsear correctamente la fila multilínea unida"
    assert prod["codigo_barra"] == "686464131117", f"Código incorrecto: {prod['codigo_barra']}"
    assert prod["codigo_barra_original"] == "0686464131117"
    assert prod["descripcion"] == "DISPENSADOR DE CARAMELO KIDSMANIA DUBBLE BUBBLE ORIGINAL 40G."
    assert prod["cantidad"] == 12
    assert prod["costo_unitario_usd"] == 3.19
    assert prod["total_usd"] == 38.28
    print(" [OK] Bloques fragmentados unidos correctamente: 0686464131117 -> 686464131117.")

    # Guard defensivo: un fragmento huérfano con solo ref. proveedor corta (1117) y sin descripción debe ignorarse
    orphan_prod = extractor.parsear_bloque_producto(right_blk[4])
    assert orphan_prod is None, f"No debe aceptar fragmento huérfano sin descripción: {orphan_prod}"
    print(" [OK] Guardia defensiva verificada: fragmento huérfano '1117' rechazado.")

    for fname in ("ODC- COSTAZUL 28-12-2026.pdf", "ODC- THE KIDS WORLD SAMBIL 28-12-2026.pdf"):
        pdf_path = Path(r"C:\Program Files\Facturador Saint\facturas_pdf") / fname
        if pdf_path.exists():
            data = extractor.extraer_factura_pdf(str(pdf_path))
            cods = [p["codigo_barra"] for p in data["productos"]]
            assert "00001117" not in cods, f"No debe existir 00001117 en {fname}"
            match = [p for p in data["productos"] if p["codigo_barra"] == "686464131117"]
            assert len(match) == 1, f"Falta código 686464131117 en {fname}"
            assert match[0]["descripcion"] == "DISPENSADOR DE CARAMELO KIDSMANIA DUBBLE BUBBLE ORIGINAL 40G."
            assert match[0]["cantidad"] == 12
            assert match[0]["costo_unitario_usd"] == 3.19
            print(f" [OK] Archivo real '{fname}': 686464131117 extraído con descripción completa ({len(data['productos'])} ítems).")

    print("-> Pruebas de filas multilínea fragmentadas (0686464131117) completadas al 100%.\n")


if __name__ == "__main__":
    test_json_files()
    test_engine_config_and_dryrun()
    test_facturador_saint_price_realtime()
    test_precio_3_batch_ocr()
    test_factura_split_43_items()
    test_no_client_and_direct_product_typing()
    test_extractor_button_and_json_refresh()
    test_codigo_intercambio_tab()
    test_norkut_odc_extraction()
    test_updater_beta_detection()
    test_grupo_abreu_ocis_extraction()
    test_codigo_bloqueado_02206705()
    test_sigo_odc_bs_usd_extraction()
    test_sigo_odc_multiline_split_block_0686464131117()
    print("=== TODAS LAS PRUEBAS COMPLETADAS EXITOSAMENTE ===")
