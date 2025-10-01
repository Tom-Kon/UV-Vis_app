# =====================
# Imports
# =====================

import panel as pn
import re
import time
from time import sleep
from datetime import datetime
import serial
import threading
import pandas as pd
import io
import asyncio
import threading
from bokeh.models.widgets.tables import CheckboxEditor, NumberEditor, SelectEditor

pn.extension('tabulator')

# =====================
# Global variables
# =====================
mock_mode = False
sample_lock = threading.Lock()
ser = None
latest_blank_value = None
latest_blank_value_2 = None

startup_response = ""
startup = True
currentCell = "B"
Show_manual_sample_table_1 = False
which_table = 1
which_download = 1
add_manual_table = False
Show_manual_sample_table_2 = False
Show_auto_sample_table_1 = False
triplicate = False


# =====================
# Serial Port Init
# =====================
def init_serial():
    global mock_mode
    try:
        ser = serial.Serial(
            port='COM3', baudrate=19200, bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_ONE,
            timeout=1, xonxoff=False, rtscts=False, dsrdtr=False
        )
        ser.setRTS(True)
        ser.setDTR(True)
        ser.reset_input_buffer()
        ser.reset_output_buffer()
        return ser
    except Exception:
        mock_mode = True
        return None

ser = init_serial()

# =====================
# Serial Command Logic
# =====================
def send_command_and_wait_response(ser, command, timeout):
    if mock_mode or ser is None:
        return f"(Mocked response) Command `{command}` sent successfully."
    with sample_lock:
        ser.reset_input_buffer()
        ser.write((command + '\r').encode('ascii'))
        response = b""
        start = time.time()
        while time.time() - start < timeout:
            if ser.in_waiting:
                response += ser.read(ser.in_waiting)
            else:
                time.sleep(0.05)
    return response.decode('ascii', errors='ignore').strip()

def run_startup_commands():
    if not ser and not mock_mode:
        return "Serial port could not be opened."
    
    responses = []
    cmds = ['\r', 'REMOTE 1', 'TURRET 0', 'Unlock 4092', 'Debug 0', 'tungsten', 'tc 1', 'UNLOCK 0', 'ABS', 'GOTO 273']
    
    for cmd in cmds:
        # Use longer timeout for TURRET 0, shorter for the rest
        if cmd.strip().upper() in ["TURRET 0", "GOTO 273"]:
            timeout = 3.0
        else:
            timeout = 0.5
        
        resp = send_command_and_wait_response(ser, cmd, timeout=timeout)
        responses.append(f"> {cmd}\n{resp}\n")
    
    return "\n".join(responses)


# =====================
# Sample Table Logic
# =====================
measurement_log_df = pd.DataFrame(columns=["Sample name", "Absorption"])
def build_sample_table(df):
    return pn.widgets.Tabulator(
        df.copy(),
        selectable='checkbox',
        width=400,
        show_index=False,
        editors={"Absorption": None}
    )

manual_sample_table_1 = build_sample_table(measurement_log_df)
manual_sample_table_2 = build_sample_table(measurement_log_df)
auto_sample_table = build_sample_table(measurement_log_df)

# Create the DataFrame with preset values
autoInputSampleTable = pd.DataFrame({
    "Cell number": ["blank"] + list(map(str, range(1, 6))),
    "Sample name": ["blank"] + [""] * 5
})

def build_auto_table(df):
    return pn.widgets.Tabulator(
        df.copy(),
        layout='fit_data',
        show_index=False,
        editors={"Cell number": None},  # Make 'Cell number' non-editable
        sortable=False  # Disable column reordering
    )
auto_input_sample_table = build_auto_table(autoInputSampleTable)


# =====================
# Functions
# =====================

async def run_async_startup():
    global startup, startup_response

    # Disable navigation during loading
    btn_control.disabled = True
    btn_auto.disabled = True
    btn_startup.disabled = True

    startup_response_lines = []
    cmds = ['\r', 'REMOTE 1', 'Unlock 4092', 'Debug 0', 'tungsten', 'tc 1', 'UNLOCK 0','TURRET 0', 'ABS', 'GOTO 273']

    for i, cmd in enumerate(cmds):
        if cmd.strip().upper() in ["TURRET 0", "GOTO 273"]:
            timeout = 7
        else:
            timeout = 0.5
        resp = await asyncio.to_thread(send_command_and_wait_response, ser, cmd, timeout=timeout)
        startup_response_lines.append(f"> {cmd}\n{resp}\n")
        progress_bar.value = int((i + 1) / len(cmds) * 100)
        await asyncio.sleep(0.1)  # Optional: smooth visual step

    startup_response = "\n".join(startup_response_lines)
    startup = False

    # Enable navigation again
    btn_control.disabled = False
    btn_auto.disabled = False
    btn_startup.disabled = False

    # Show the main control panel
    main_area[:] = [page_control_panel()]

def enforce_row_0_lock(event=None):
    temp = pd.DataFrame(auto_input_sample_table.value)
    value = temp.iloc[0]["Sample name"]
    if value != "blank":
        temp = auto_input_sample_table.value
        temp.loc[0, 'Sample name'] = "blank"
        auto_input_sample_table.value = temp  # Set the first row's Sample name to "blank"
        print(temp)
        # temp[0,1] = "blank"  # Set the first row's Sample name to "blank"
        # auto_input_sample_table.value = temp  # 🔁 reassign to trigger UI update

def delete_row_button_fc(which_table):
    global manual_sample_table_1, manual_sample_table_2

    if which_table == 1:
        selected_rows = manual_sample_table_1.selection
        if not selected_rows:
            output_pane.object = "No rows selected for deletion."
            return
        df = pd.DataFrame(manual_sample_table_1.value)
        df = df.drop(index=selected_rows).reset_index(drop=True)
        manual_sample_table_1.value = df.copy()

    elif which_table == 2:
        selected_rows = manual_sample_table_2.selection
        if not selected_rows:
            output_pane.object = "No rows selected for deletion."
            return
        df = pd.DataFrame(manual_sample_table_2.value)
        df = df.drop(index=selected_rows).reset_index(drop=True)
        manual_sample_table_2.value = df.copy()

    output_pane.object = f"Deleted rows: {selected_rows}"

def delete_row_button_auto_fc(event=None):
    global auto_sample_table
    selected_rows = auto_sample_table.selection  # returns list of row indices
    if not selected_rows:
        output_pane.object = "No rows selected for deletion."
        return
    # Drop the selected rows from the DataFrame
    df = pd.DataFrame(auto_sample_table.value)
    df = df.drop(index=selected_rows).reset_index(drop=True)
    auto_sample_table.value = df.copy()

    # Update the table
    output_pane.object = f"Deleted rows from auto table: {selected_rows}"

def generate_excel(which_download):
    excel_buffer = io.BytesIO()
    if which_download == 1:
        pd.DataFrame(manual_sample_table_1.value).to_excel(excel_buffer, index=False, engine='xlsxwriter')
    elif which_download == 2:
        pd.DataFrame(manual_sample_table_2.value).to_excel(excel_buffer, index=False, engine='xlsxwriter')
    excel_buffer.seek(0)
    return excel_buffer

def generate_excel_auto():
    excel_buffer = io.BytesIO()
    pd.DataFrame(auto_sample_table.value).to_excel(excel_buffer, index=False, engine='xlsxwriter')
    excel_buffer.seek(0)
    return excel_buffer

def send_turret_command(event=None):
    global currentCell

    btn_control.disabled = True
    btn_auto.disabled = True
    btn_startup.disabled = True
    blank_subtract_checkbox.disabled = True
    goto_input.disabled = True
    goto_button.disabled = True
    delete_row_button.disabled = True
    sample_button.disabled = True
    export_download.disabled = True
    cell_select.disabled = True
    add_manual_table_btn.disabled = True
    sample_button2.disabled = True
    delete_row_button2.disabled = True
    blank_subtract_checkbox2.disabled = True
    export_download.disabled = True
    export_download2.disabled = True

    selection = cell_select.value
    cmd = "TURRET 0" if selection == 'B' else f"TURRET {selection}"
    resp = send_command_and_wait_response(ser, cmd, timeout = 2)
    output_pane.object += f"\n\nSent: `{cmd}`\nResponse: {resp}"
    match = re.search(r"TURRET\s+(\d+)", resp)
    currentCell = match.group(1) if match else "Unknown"
    if currentCell == "0":
        currentCell = "B"
    sleep(0.5)

    btn_control.disabled = False
    btn_auto.disabled = False
    btn_startup.disabled = False
    blank_subtract_checkbox.disabled = False
    goto_input.disabled = False
    goto_button.disabled = False
    delete_row_button.disabled = False
    sample_button.disabled = False
    export_download.disabled = False
    cell_select.disabled = False
    add_manual_table_btn.disabled = False
    sample_button2.disabled = False
    delete_row_button2.disabled = False
    blank_subtract_checkbox2.disabled = False
    export_download.disabled = False
    export_download2.disabled = False

def send_goto_command(event=None):
    btn_control.disabled = True
    btn_auto.disabled = True
    btn_startup.disabled = True
    blank_subtract_checkbox.disabled = True
    goto_input.disabled = True
    goto_button.disabled = True
    delete_row_button.disabled = True
    sample_button.disabled = True
    export_download.disabled = True
    cell_select.disabled = True
    add_manual_table_btn.disabled = True
    sample_button2.disabled = True
    delete_row_button2.disabled = True
    blank_subtract_checkbox2.disabled = True
    export_download.disabled = True
    export_download2.disabled = True

    value = goto_input.value.strip()
    if not value.isdigit():
        output_pane.object += "\n\nInvalid GOTO value."
        return
    if not (190 <= int(value) <= 1100):
        show_error("Error : Wavelength value must be between 190 and 1100 nm.", duration=5)
        return
    cmd = f"GOTO {value}"
    resp = send_command_and_wait_response(ser, cmd, timeout = 2)
    output_pane.object += f"\n\nSent: `{cmd}`\nResponse: {resp}"

    sleep(0.5)

    btn_control.disabled = False
    btn_auto.disabled = False
    btn_startup.disabled = False
    blank_subtract_checkbox.disabled = False
    goto_input.disabled = False
    goto_button.disabled = False
    delete_row_button.disabled = False
    sample_button.disabled = False
    export_download.disabled = False
    cell_select.disabled = False
    add_manual_table_btn.disabled = False
    sample_button2.disabled = False
    delete_row_button2.disabled = False
    blank_subtract_checkbox2.disabled = False
    export_download.disabled = False
    export_download2.disabled = False

def show_table(event=None):
    global Show_manual_sample_table_1
    Show_manual_sample_table_1 = True
    show_control()

def show_auto_table(event=None):
    global Show_auto_sample_table_1
    Show_auto_sample_table_1 = True
    show_auto()

def send_sample_command(which_table):
    global measurement_log_df, latest_blank_value, latest_blank_value_2

    btn_control.disabled = True
    btn_auto.disabled = True
    btn_startup.disabled = True
    blank_subtract_checkbox.disabled = True
    goto_input.disabled = True
    goto_button.disabled = True
    delete_row_button.disabled = True
    sample_button.disabled = True
    export_download.disabled = True
    cell_select.disabled = True
    add_manual_table_btn.disabled = True
    sample_button2.disabled = True
    delete_row_button2.disabled = True
    blank_subtract_checkbox2.disabled = True
    export_download.disabled = True
    export_download2.disabled = True

    if which_table == 1:
        subtrblank = blank_subtract_checkbox.value
        blank_value = latest_blank_value
        table = manual_sample_table_1

    elif which_table == 2:
        subtrblank = blank_subtract_checkbox2.value
        blank_value = latest_blank_value_2
        table = manual_sample_table_2

    temp = pd.DataFrame(table.value)
    raw_resp = send_command_and_wait_response(ser, 'SAMPLE', timeout = 2)
    match = re.search(r"([\d\.]+)\s*A", raw_resp)

    if not match:
        output_pane.object = f"No valid ' A' response.\nRaw: {raw_resp}"
        return
    
    measured_value = float(match.group(1))
    is_blank = (cell_select.value == 'B')

    if is_blank:
        blank_value = measured_value
        if which_table == 1:
            latest_blank_value = measured_value
        elif which_table == 2:
            latest_blank_value_2 = measured_value
    corrected_value = measured_value - blank_value if subtrblank and blank_value and not is_blank else measured_value
    absorption_display = f"{corrected_value:.3f}" + (" (blank)" if is_blank else "")

    sample_name = datetime.now().strftime("%H:%M:%S") + f", cell {currentCell}"

    temp = pd.concat([
        temp,
        pd.DataFrame([[sample_name, absorption_display]], columns=["Sample name", "Absorption"])
    ], ignore_index=True)

    if which_table == 1:
        manual_sample_table_1.value = temp.copy()
    elif which_table == 2:
        manual_sample_table_2.value = temp.copy()

    output_pane.object = f"Sample measured: {absorption_display} A"

    sleep(0.5)

    btn_control.disabled = False
    btn_auto.disabled = False
    btn_startup.disabled = False
    blank_subtract_checkbox.disabled = False
    goto_input.disabled = False
    goto_button.disabled = False
    delete_row_button.disabled = False
    sample_button.disabled = False
    export_download.disabled = False
    cell_select.disabled = False
    add_manual_table_btn.disabled = False
    sample_button2.disabled = False
    delete_row_button2.disabled = False
    blank_subtract_checkbox2.disabled = False
    export_download.disabled = False
    export_download2.disabled = False

def send_auto_sample_command(event=None):
    global auto_input_sample_table, triplicate

    btn_control.disabled = True
    btn_auto.disabled = True
    btn_startup.disabled = True
    blank_subtract_checkbox_auto.disabled = True
    goto_input.disabled = True
    goto_button.disabled = True
    triplicate.disabled = True
    delete_row_button_auto.disabled = True
    auto_sample_button.disabled = True
    export_download_auto.disabled = True
    auto_input_sample_table.editors = {"Sample name": None}

    enforce_row_0_lock()

    if triplicate.value:
        extraloops = 3
    else:
        extraloops = 1
    temp = pd.DataFrame(auto_input_sample_table.value)
    blank_value = None  # <-- Add this line
    for j in range(extraloops):
        for i in range(len(temp)):
            sample_name = temp.iloc[i]["Sample name"]
            # Check if not None and not empty after stripping spaces
            if isinstance(sample_name, str) and sample_name.strip():
                loc = ("TURRET " + str(i))
                send_command_and_wait_response(ser, loc, timeout = 2)
                sleep(2)
                raw_resp = send_command_and_wait_response(ser, 'SAMPLE', timeout = 2)
                sleep(0.5)
                match = re.search(r"([\d\.]+)\s*A", raw_resp)
                if not match:
                    output_pane.object = f"No valid ' A' response.\nRaw: {raw_resp}"
                    return
                measured_value = float(match.group(1))

                if sample_name == "blank": blank_value = measured_value
                corrected_value = measured_value - blank_value if blank_subtract_checkbox_auto.value and not sample_name == "blank" else measured_value 
                if j != 0:
                    sample_name = (sample_name + "_" + str(j+1))
                df = pd.concat([
                    auto_sample_table.value,
                    pd.DataFrame([[sample_name, corrected_value]], columns=["Sample name", "Absorption"])
                ], ignore_index=True)
                auto_sample_table.value = df.copy()
                output_pane.object = f"Sample measured in auto mode: {measured_value} A"
    
    btn_control.disabled = False
    btn_auto.disabled = False
    btn_startup.disabled = False
    blank_subtract_checkbox_auto.disabled = False
    goto_input.disabled = False
    goto_button.disabled = False
    triplicate.disabled = False
    delete_row_button_auto.disabled = False
    auto_sample_button.disabled = False
    export_download_auto.disabled = False
    auto_input_sample_table = build_auto_table(auto_input_sample_table.value)
    show_auto()

# =====================
# UI Widgets
# =====================
cell_select = pn.widgets.Select(name='Cell number', options=['B', '1', '2', '3', '4', '5'], width = 100)
sample_button = pn.widgets.Button(name='Measure absorption', button_type='warning')
auto_sample_button = pn.widgets.Button(name='Measure absorption', button_type='warning')
blank_subtract_checkbox = pn.widgets.Checkbox(name="Subtract latest blank", value=False, margin=(15, 0, 0, 0))
blank_subtract_checkbox_auto = pn.widgets.Checkbox(name="Subtract blank", value=False, margin=(15, 0, 0, 0))
goto_input = pn.widgets.TextInput(name="Current wavelength (nm)", value="273", width = 100)
goto_button = pn.widgets.Button(name="Set wavelength (nm)", button_type="primary", margin=(33, 0, 0, 0))
output_pane = pn.pane.Markdown("## Session log", sizing_mode="stretch_width")

# Replace error_pane definition:
error_pane = pn.pane.HTML("", sizing_mode="stretch_width", margin=(40, 0, 0, 0))

def show_error(msg, duration=2):
    error_pane.object = f"""
    <div style="color: red; font-weight: bold;">
        {msg}
    </div>
    """
    # Clear the error after `duration` seconds using a background thread
    def clear():
        time.sleep(duration)
        error_pane.object = ""
    threading.Thread(target=clear, daemon=True).start()
    
delete_row_button = pn.widgets.Button(name="Delete selected rows", button_type="danger")
btn_control = pn.widgets.Button(name="Manual measurement", button_type="primary", width=200)
btn_auto = pn.widgets.Button(name="Automatic measurement", button_type="primary", width=200)
btn_startup = pn.widgets.Button(name="Logs", button_type="primary", width=200)
add_manual_table_btn = pn.widgets.Button(name="Add additional sample table", button_type="primary", width=200, margin=(33, 0, 0, 0))
sample_button2 = pn.widgets.Button(name='Measure absorption', button_type='warning')
delete_row_button2 = pn.widgets.Button(name="Delete selected rows", button_type="danger")
blank_subtract_checkbox2 = pn.widgets.Checkbox(name="Subtract latest blank", value=False, margin=(15, 0, 0, 0))
delete_row_button_auto = pn.widgets.Button(name="Delete selected rows", button_type="danger")
triplicate = pn.widgets.Checkbox(name="Perform measurement in triplicate", value=False, margin=(15, 0, 0, 0))

export_download = pn.widgets.FileDownload(
    callback=lambda: generate_excel(which_download=1),
    filename="sample_log.xlsx",
    button_type="primary",
    label="Export & Download Excel"
)

export_download2 = pn.widgets.FileDownload(
    callback=lambda: generate_excel(which_download=2),
    filename="sample_log.xlsx",
    button_type="primary",
    label="Export & Download Excel"
)

export_download_auto = pn.widgets.FileDownload(
    callback=generate_excel_auto,
    filename="auto_sample_log.xlsx",
    button_type="primary",
    label="Export & Download Excel"
)

# =====================
# Button definitions
# =====================
delete_row_button.on_click(lambda event: delete_row_button_fc(which_table=1))
delete_row_button2.on_click(lambda event: delete_row_button_fc(which_table=2))

cell_select.param.watch(send_turret_command, 'value')
goto_button.on_click(send_goto_command)

def sample_button_callback(event=None):
    show_table() 
    send_sample_command(which_table=1)
sample_button.on_click(sample_button_callback)

def add_man_table_callback(event=None):
    global Show_manual_sample_table_2
    Show_manual_sample_table_2 = True
    show_control()

add_manual_table_btn.on_click(add_man_table_callback)
sample_button2.on_click(lambda event: send_sample_command(which_table=2))

def sample_button_callback(event=None):
    show_auto_table() 
    send_auto_sample_command()

auto_sample_button.on_click(sample_button_callback)

delete_row_button_auto.on_click(delete_row_button_auto_fc)

# =====================
# Pages and UI
# =====================
def page_control_panel():
    components = [
        pn.pane.Markdown("## Manual measurement"),
        pn.Row(goto_input, goto_button, pn.Spacer(width=10), error_pane),
        pn.Spacer(height=20),
    ]

    # Row: cell_select (+ add_manual_table_btn if shown)
    row_items = [cell_select]
    if Show_manual_sample_table_1:
        row_items.append(add_manual_table_btn)
    components.append(pn.Row(*row_items))
    components.append(pn.Spacer(height=30))

    # Row: sample_button (+ delete_row_button, blank_subtract_checkbox if shown)
    row_items = [sample_button, blank_subtract_checkbox]
    if Show_manual_sample_table_1:
        row_items.append(delete_row_button)
        if Show_manual_sample_table_2:
            row_items.append(pn.Spacer(width=60))
            row_items.append(sample_button2)
            row_items.append(delete_row_button2)
            row_items.append(blank_subtract_checkbox2)
    components.append(pn.Row(*row_items))

    # Tables row
    if Show_manual_sample_table_1:
        table_row = [manual_sample_table_1]
        if Show_manual_sample_table_2:
            table_row.append(pn.Spacer(width=85))
            table_row.append(manual_sample_table_2)
        components.append(pn.Row(*table_row))

        # Export row
        export_row = [export_download]
        if Show_manual_sample_table_2:
            export_row.append(pn.Spacer(width=325))
            export_row.append(export_download2)
        components.append(pn.Row(*export_row))
    return pn.Column(*components, sizing_mode="stretch_width")

def page_automatic_measurement():
    components = [
        pn.pane.Markdown("## Automatic measurement"),
        pn.Row(goto_input, goto_button),
        pn.Spacer(height=20),
        pn.Row(blank_subtract_checkbox_auto, pn.Spacer(width=10), triplicate),
        pn.Spacer(height=20),
    ]

    row_items = [auto_sample_button]
    if Show_auto_sample_table_1:
        row_items.append(pn.Spacer(width=220))
        row_items.append(delete_row_button_auto)
    components.append(pn.Row(*row_items))

    row_items = [auto_input_sample_table]
    if Show_auto_sample_table_1:
        row_items.append(pn.Spacer(width=85))
        row_items.append(auto_sample_table)
    components.append(pn.Row(*row_items))

    if Show_auto_sample_table_1:
        components.append(
        pn.Row(pn.Spacer(width=380), export_download_auto)
    )
    return pn.Column(*components, sizing_mode="stretch_width")

def page_startup_log():
    global startup, startup_response
    if startup:
        startup_response = run_startup_commands()
        startup = False
    return pn.Column(
        output_pane,
        pn.pane.Markdown("## Startup log"),
        pn.pane.Markdown(f"```\n{startup_response}\n```")
    )

main_area = pn.Column(page_control_panel(), sizing_mode="stretch_both")

def show_control(event=None):
    main_area.clear()
    main_area.append(page_control_panel())

def show_startup(event=None):
    main_area.clear()
    main_area.append(page_startup_log())

def show_auto(event=None):
    main_area.clear()
    main_area.append(page_automatic_measurement())

sidebar = pn.Column(
    pn.pane.Markdown("### Navigation"),
    btn_control,
    btn_auto,
    btn_startup,
    sizing_mode="stretch_height",
    max_width=220,
    margin=(10, 10, 10, 10)
)

template = pn.template.BootstrapTemplate(
    title="Serial Control Panel",
    sidebar=[sidebar],
    main=[main_area],
    header_background="#001f3f",
    sidebar_width=250,
    theme=pn.template.DarkTheme,
)

btn_control.on_click(show_control)
btn_startup.on_click(show_startup)
btn_auto.on_click(show_auto)

def on_session_destroyed(session_context):
    print("Session closed — sending REMOTE 0 and closing serial port.")
    send_command_and_wait_response(ser, "REMOTE 0", timeout = 0.25)
    if ser and ser.is_open:
        ser.close()

pn.state.on_session_destroyed(on_session_destroyed)

# Show loading bar initially in main area
progress_bar = pn.indicators.Progress(name="Running startup commands...", value=0, max=100)
main_area[:] = [pn.Column("## Initializing system...", progress_bar)]

# Delay startup slightly so loading bar is rendered first
async def delayed_startup():
    await asyncio.sleep(0.2)  # Give UI time to render first
    await run_async_startup()

pn.state.onload(lambda: asyncio.get_event_loop().create_task(delayed_startup()))


template.servable()

if __name__ == "__main__":
    def add_session_destroyed_handler(doc):
        doc.on_session_destroyed(on_session_destroyed)
    pn.serve(template, on_session_created=add_session_destroyed_handler)
