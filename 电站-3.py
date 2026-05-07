import json
from datetime import datetime
import threading
import tkinter as tk
from tkinter import ttk, messagebox

import paho.mqtt.client as mqtt

# ====================== MQTT连接配置 ======================
MQTT_HOST = "47.106.80.84"
MQTT_PORT = 1883
MQTT_USER = "fuzu123"
MQTT_PASS = "fuzu123"
DEFAULT_UUID = 1873101002

# ====================== 默认网关与设备映射 ======================
# 按协议补全一个较合理的默认模型：
# 网关1：管理柜 + 机组1~6 + 调速器1~6
# 网关2：前池/清污机/前阀/变压器
DEFAULT_GATEWAY_DEVICES = {
    1: [1, 11, 12, 13, 14, 15, 16, 21, 22, 23, 24, 25, 26]
}

# ====================== 点位字段定义 ======================
# 附录1：电站公共数据(devtyp=1)
FIELDS_TYPE1 = [
    "wmode", "wopen", "wstop", "wtarg", "wford", "wback", "batvol",
    "kwall", "kvarall", "usage", "trant", "alm", "err", "emg", "version",
    "schno", "schcmd", "schkw"
]

# 附录2：机组数据(devtyp=11~16)
FIELDS_TYPE2 = [
    "reop", "wmod", "kwset", "coset", "ratkw", "runsts", "volnet", "hznet",
    "ordnet", "volgen", "hzgen", "ordgen", "ia", "ib", "ic", "ilici", "dw15",
    "kw", "kvar", "cosf", "tempz", "tempt", "temp1", "temp2", "temp3", "temp4",
    "kwhall", "kvrhall", "ddsts", "alm", "err", "emg", "version"
]

# 附录3：辅助设备数据(devtyp=21----)
FIELDS_TYPE3 = [
    "adjcom", "adjset", "adjop", "adjpos", "adjup", "adjdwn",
    "vavcom", "vavset", "vavop", "vavpos",
    "qwjcom", "qwjset", "qwjop"
]

# Topic类型
MSG_TYPES = ["上线报文", "运行数据", "故障报文", "事件报文", "离线报文"]

# 设备类型说明
DEVTYPE_DESC = {
    1: "管理柜/电站公共数据",
    2: "管理柜2",
    3: "管理柜3",
    4: "管理柜4",
    5: "管理柜5",
    6: "管理柜6",
    7: "管理柜7",
    8: "管理柜8",
    9: "管理柜9",
    11: "机组1",
    12: "机组2",
    13: "机组3",
    14: "机组4",
    15: "机组5",
    16: "机组6",
    21: "调速器1",
    22: "调速器2",
    23: "调速器3",
    24: "调速器4",
    25: "调速器5",
    26: "调速器6",
    27: "调速器7",
    28: "调速器8",
    29: "调速器9",
    31: "前池1",
    32: "前池2",
    33: "前池3",
    34: "前池4",
    35: "前池5",
    36: "前池6",
    37: "前池7",
    38: "前池8",
    39: "前池9",
    41: "清污机1",
    42: "清污机2",
    43: "清污机3",
    44: "清污机4",
    45: "清污机5",
    46: "清污机6",
    47: "清污机7",
    48: "清污机8",
    49: "清污机9",
    51: "前阀1",
    52: "前阀2",
    53: "前阀3",
    54: "前阀4",
    55: "前阀5",
    56: "前阀6",
    57: "前阀7",
    58: "前阀8",
    59: "前阀9",
    61: "变压器1",
    62: "变压器2",
    63: "变压器3",
    64: "变压器4",
    65: "变压器5",
    66: "变压器6",
    67: "变压器7",
    68: "变压器8",
    69: "变压器9",
}


class MqttGuiReporter:
    def __init__(self, root):
        self.root = root
        self.root.title("灌区后台 MQTT 手动上报工具")
        self.root.geometry("1280x820")

        self.client = None
        self.connected = False
        self.current_fields = []
        self.field_vars = {}
        self.log_lock = threading.Lock()

        self.gateway_devices = DEFAULT_GATEWAY_DEVICES.copy()

        self.build_ui()
        self.refresh_gateway_list()
        self.refresh_device_list()
        self.rebuild_fields()
        self.preview_payload()

    # ====================== UI ======================
    def build_ui(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill=tk.X)

        ttk.Label(top, text="服务器地址").grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.host_var = tk.StringVar(value=MQTT_HOST)
        ttk.Entry(top, textvariable=self.host_var, width=18).grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(top, text="端口").grid(row=0, column=2, sticky=tk.W, padx=4, pady=4)
        self.port_var = tk.StringVar(value=str(MQTT_PORT))
        ttk.Entry(top, textvariable=self.port_var, width=8).grid(row=0, column=3, padx=4, pady=4)

        ttk.Label(top, text="用户名").grid(row=0, column=4, sticky=tk.W, padx=4, pady=4)
        self.user_var = tk.StringVar(value=MQTT_USER)
        ttk.Entry(top, textvariable=self.user_var, width=12).grid(row=0, column=5, padx=4, pady=4)

        ttk.Label(top, text="密码").grid(row=0, column=6, sticky=tk.W, padx=4, pady=4)
        self.pass_var = tk.StringVar(value=MQTT_PASS)
        ttk.Entry(top, textvariable=self.pass_var, width=12, show="*").grid(row=0, column=7, padx=4, pady=4)

        ttk.Label(top, text="UUID").grid(row=0, column=8, sticky=tk.W, padx=4, pady=4)
        self.uuid_var = tk.StringVar(value=str(DEFAULT_UUID))
        ttk.Entry(top, textvariable=self.uuid_var, width=16).grid(row=0, column=9, padx=4, pady=4)

        ttk.Button(top, text="连接MQTT", command=self.connect_mqtt).grid(row=0, column=10, padx=8, pady=4)
        ttk.Button(top, text="断开连接", command=self.disconnect_mqtt).grid(row=0, column=11, padx=4, pady=4)

        middle = ttk.Panedwindow(self.root, orient=tk.HORIZONTAL)
        middle.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        left = ttk.Frame(middle, padding=8)
        right = ttk.Frame(middle, padding=8)
        middle.add(left, weight=3)
        middle.add(right, weight=2)

        basic = ttk.LabelFrame(left, text="基础参数", padding=8)
        basic.pack(fill=tk.X)

        ttk.Label(basic, text="报文类型").grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.msg_type_var = tk.StringVar(value="运行数据")
        msg_type_box = ttk.Combobox(
            basic,
            textvariable=self.msg_type_var,
            values=MSG_TYPES,
            state="readonly",
            width=18,
        )
        msg_type_box.grid(row=0, column=1, padx=4, pady=4)
        msg_type_box.bind("<<ComboboxSelected>>", lambda e: self.preview_payload())

        ttk.Label(basic, text="网关编号").grid(row=0, column=2, sticky=tk.W, padx=4, pady=4)
        self.gateway_var = tk.StringVar()
        self.gateway_box = ttk.Combobox(basic, textvariable=self.gateway_var, state="readonly", width=12)
        self.gateway_box.grid(row=0, column=3, padx=4, pady=4)
        self.gateway_box.bind("<<ComboboxSelected>>", lambda e: self.refresh_device_list())

        ttk.Label(basic, text="设备类型").grid(row=0, column=4, sticky=tk.W, padx=4, pady=4)
        self.devtyp_var = tk.StringVar()
        self.devtyp_box = ttk.Combobox(basic, textvariable=self.devtyp_var, state="readonly", width=14)
        self.devtyp_box.grid(row=0, column=5, padx=4, pady=4)
        self.devtyp_box.bind("<<ComboboxSelected>>", lambda e: self.on_devtyp_changed())

        ttk.Label(basic, text="设备说明").grid(row=0, column=6, sticky=tk.W, padx=4, pady=4)
        self.dev_desc_var = tk.StringVar(value="")
        ttk.Entry(basic, textvariable=self.dev_desc_var, width=24, state="readonly").grid(row=0, column=7, padx=4, pady=4)

        ttk.Label(basic, text="时间戳").grid(row=1, column=0, sticky=tk.W, padx=4, pady=4)
        self.ts_var = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        ttk.Entry(basic, textvariable=self.ts_var, width=22).grid(row=1, column=1, padx=4, pady=4)
        ttk.Button(basic, text="填入当前时间", command=self.fill_now).grid(row=1, column=2, padx=4, pady=4)

        ttk.Label(basic, text="qs").grid(row=1, column=3, sticky=tk.W, padx=4, pady=4)
        self.qs_var = tk.StringVar(value="192")
        ttk.Entry(basic, textvariable=self.qs_var, width=12).grid(row=1, column=4, padx=4, pady=4)

        ttk.Label(basic, text="控制应答ret").grid(row=1, column=5, sticky=tk.W, padx=4, pady=4)
        self.ret_var = tk.StringVar(value="1")
        ttk.Combobox(
            basic,
            textvariable=self.ret_var,
            values=["0", "1", "2"],
            state="readonly",
            width=10
        ).grid(row=1, column=6, padx=4, pady=4)

        actions = ttk.Frame(left)
        actions.pack(fill=tk.X, pady=(8, 6))
        ttk.Button(actions, text="生成JSON预览", command=self.preview_payload).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="发送当前报文", command=self.send_current_payload).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="清空字段值", command=self.clear_fields).pack(side=tk.LEFT, padx=4)

        fields_frame = ttk.LabelFrame(left, text="字段输入区", padding=8)
        fields_frame.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(fields_frame)
        scrollbar = ttk.Scrollbar(fields_frame, orient="vertical", command=canvas.yview)
        self.fields_inner = ttk.Frame(canvas)

        self.fields_inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.fields_inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        preview_frame = ttk.LabelFrame(right, text="JSON预览", padding=8)
        preview_frame.pack(fill=tk.BOTH, expand=True)
        self.preview_text = tk.Text(preview_frame, height=24, wrap=tk.NONE)
        self.preview_text.pack(fill=tk.BOTH, expand=True)

        btns = ttk.Frame(right)
        btns.pack(fill=tk.X, pady=6)
        ttk.Button(btns, text="加载上线模板", command=lambda: self.load_template("上线报文")).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="加载运行模板", command=lambda: self.load_template("运行数据")).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="加载故障模板", command=lambda: self.load_template("故障报文")).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="加载事件模板", command=lambda: self.load_template("事件报文")).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="加载离线模板", command=lambda: self.load_template("离线报文")).pack(side=tk.LEFT, padx=4)

        log_frame = ttk.LabelFrame(right, text="运行日志", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True)
        self.log_text = tk.Text(log_frame, height=16)
        self.log_text.pack(fill=tk.BOTH, expand=True)

    # ====================== MQTT ======================
    def connect_mqtt(self):
        if self.connected:
            self.write_log("已经连接，无需重复连接")
            return

        try:
            host = self.host_var.get().strip()
            port = int(self.port_var.get().strip())
            user = self.user_var.get().strip()
            pwd = self.pass_var.get().strip()
            uuid = self.uuid_var.get().strip()

            # 生成遗嘱消息
            will_topic = f"aut/plat/will/{uuid}"
            will_payload = {
                "will": f"{uuid} connect lost!",
                "gatewayid": int(self.gateway_var.get().strip()),
                "devtyps": self.get_all_devtyps_for_current_gateway(),
            }

            self.client = mqtt.Client(protocol=mqtt.MQTTv311)
            self.client.username_pw_set(user, pwd)

            # 设置遗嘱消息
            self.client.will_set(
                will_topic,
                payload=json.dumps(will_payload, ensure_ascii=False),
                qos=0,
                retain=False
            )

            self.client.on_connect = self.on_connect
            self.client.on_message = self.on_message
            self.client.on_disconnect = self.on_disconnect

            self.client.connect(host, port, 60)
            self.client.loop_start()
            self.connected = True
            self.write_log(f"MQTT 已连接: {host}:{port}")
            self.write_log(f"已设置遗嘱 Topic: {will_topic}")
        except Exception as e:
            messagebox.showerror("连接失败", str(e))
            self.write_log(f"MQTT 连接失败: {e}")

    def disconnect_mqtt(self):
        try:
            if self.client:
                self.client.loop_stop()
                self.client.disconnect()
            self.connected = False
            self.write_log("MQTT 已断开")
        except Exception as e:
            self.write_log(f"断开异常: {e}")

    def on_connect(self, client, userdata, flags, rc):
        uuid = self.uuid_var.get().strip()
        try:
            topics = [
                (f"aut/plat/setdata/{uuid}", 0),
                (f"aut/plat/settime/{uuid}", 0),
            ]
            for topic, qos in topics:
                client.subscribe(topic, qos=qos)
                self.write_log(f"已订阅: {topic}")

            self.write_log(f"MQTT 连接成功，返回码={rc}")
        except Exception as e:
            self.write_log(f"订阅异常: {e}")

    def on_disconnect(self, client, userdata, rc):
        self.connected = False
        self.write_log(f"MQTT 已断开，返回码={rc}")

    def on_message(self, client, userdata, msg):
        try:
            text = msg.payload.decode("utf-8")
            payload = json.loads(text)
            self.write_log(f"收到消息 {msg.topic}:\n{json.dumps(payload, ensure_ascii=False, indent=4)}")

            uuid = self.uuid_var.get().strip()

            # 处理后台下发控制
            if msg.topic == f"aut/plat/setdata/{uuid}":
                reply = {
                    "reqid": payload.get("reqid"),
                    "gatewayid": payload.get("gatewayid"),
                    "devtyp": payload.get("devtyp"),
                    "data": {
                        "ret": int(self.ret_var.get().strip())
                    },
                }
                ack_topic = f"aut/plat/setack/{uuid}"
                client.publish(ack_topic, json.dumps(reply, ensure_ascii=False))
                self.write_log(f"已自动回复控制应答到 {ack_topic}")
                self.write_log(json.dumps(reply, ensure_ascii=False, indent=4))

            # 处理后台设置时间
            elif msg.topic == f"aut/plat/settime/{uuid}":
                remote_ts = payload.get("ts")
                if remote_ts:
                    self.ts_var.set(str(remote_ts))
                    self.write_log(f"已收到后台校时指令，时间更新为: {remote_ts}")
                else:
                    self.write_log("收到 settime 指令，但未发现 ts 字段")

        except Exception as e:
            self.write_log(f"处理订阅消息异常: {e}")

    # ====================== 业务逻辑 ======================
    def fill_now(self):
        self.ts_var.set(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self.preview_payload()

    def get_all_devtyps_for_current_gateway(self):
        try:
            gateway_id = int(self.gateway_var.get().strip())
            return self.gateway_devices.get(gateway_id, [])
        except Exception:
            return []

    def get_fields_for_devtyp(self, devtyp):
        try:
            devtyp = int(devtyp)
        except Exception:
            return []

        if devtyp == 1:
            return FIELDS_TYPE1
        if 11 <= devtyp <= 16:
            return FIELDS_TYPE2
        if devtyp >= 21:
            return FIELDS_TYPE3
        # 2~9 / 31~69 若协议后续未补字段，先按空字段处理
        return []

    def get_devtyp_desc(self, devtyp):
        try:
            return DEVTYPE_DESC.get(int(devtyp), "未知设备")
        except Exception:
            return ""

    def refresh_gateway_list(self):
        gateways = [str(k) for k in self.gateway_devices.keys()]
        self.gateway_box["values"] = gateways
        if not self.gateway_var.get() and gateways:
            self.gateway_var.set(gateways[0])

    def refresh_device_list(self):
        self.refresh_gateway_list()

        try:
            gateway_id = int(self.gateway_var.get())
        except Exception:
            gateway_id = 1

        devices = [str(x) for x in self.gateway_devices.get(gateway_id, [])]
        self.devtyp_box["values"] = devices

        if not self.devtyp_var.get() or self.devtyp_var.get() not in devices:
            if devices:
                self.devtyp_var.set(devices[0])
            else:
                self.devtyp_var.set("")

        self.on_devtyp_changed()

    def on_devtyp_changed(self):
        self.dev_desc_var.set(self.get_devtyp_desc(self.devtyp_var.get()))
        self.rebuild_fields()
        self.preview_payload()

    def rebuild_fields(self):
        for child in self.fields_inner.winfo_children():
            child.destroy()

        self.field_vars = {}
        self.current_fields = self.get_fields_for_devtyp(self.devtyp_var.get())

        if not self.current_fields:
            ttk.Label(
                self.fields_inner,
                text="当前设备类型暂无字段定义，可用于上线/离线/基础调试。",
                foreground="gray"
            ).grid(row=0, column=0, sticky=tk.W, padx=6, pady=6)
            return

        for idx, field_name in enumerate(self.current_fields):
            row = idx // 2
            col = (idx % 2) * 3
            ttk.Label(self.fields_inner, text=field_name, width=14).grid(row=row, column=col, sticky=tk.W, padx=6, pady=4)
            var = tk.StringVar(value="")
            self.field_vars[field_name] = var

            entry = ttk.Entry(self.fields_inner, textvariable=var, width=18)
            entry.grid(row=row, column=col + 1, padx=6, pady=4)
            var.trace_add("write", lambda *_: self.preview_payload())

    def clear_fields(self):
        for var in self.field_vars.values():
            var.set("")
        self.preview_payload()

    def parse_field_value(self, value):
        value = value.strip()
        if value == "":
            return None

        low = value.lower()
        if low == "true":
            return True
        if low == "false":
            return False

        try:
            if "." in value:
                return float(value)
            return int(value)
        except ValueError:
            return value

    def get_topic(self, msg_type, uuid):
        if msg_type == "上线报文":
            return f"aut/plat/online/{uuid}"
        if msg_type == "运行数据":
            return f"aut/plat/realdata/{uuid}"
        if msg_type == "故障报文":
            return f"aut/plat/err/{uuid}"
        if msg_type == "事件报文":
            return f"aut/plat/event/{uuid}"
        if msg_type == "离线报文":
            return f"aut/plat/will/{uuid}"
        raise ValueError("未知报文类型")

    def build_payload(self):
        msg_type = self.msg_type_var.get()
        uuid = int(self.uuid_var.get().strip())
        gatewayid = int(self.gateway_var.get().strip())
        devtyp = int(self.devtyp_var.get().strip())
        ts = self.ts_var.get().strip()
        qs = int(self.qs_var.get().strip())
        topic = self.get_topic(msg_type, uuid)

        if msg_type == "上线报文":
            return topic, {
                "uuid": uuid,
                "ts": ts,
                "devtyps": self.get_all_devtyps_for_current_gateway(),
                "gatewayid": gatewayid,
                "qs": qs,
            }

        if msg_type == "离线报文":
            return topic, {
                "will": f"{uuid} connect lost!",
                "gatewayid": gatewayid,
                "devtyps": self.get_all_devtyps_for_current_gateway(),
            }

        data = {}
        for field_name, var in self.field_vars.items():
            parsed = self.parse_field_value(var.get())
            if parsed is not None:
                data[field_name] = parsed

        if msg_type == "故障报文":
            data.setdefault("sts", 1)
            data.setdefault("level", 1)
            data.setdefault("errcode", 100)
        elif msg_type == "事件报文":
            data.setdefault("level", 1)
            data.setdefault("event", 100)

        payload = {
            "ts": ts,
            "gatewayid": gatewayid,
            "qs": qs,
            f"devtyp_{devtyp}": data,
        }
        return topic, payload

    def preview_payload(self):
        try:
            topic, payload = self.build_payload()
            text = f"主题: {topic}\n\n" + json.dumps(payload, ensure_ascii=False, indent=4)
            self.preview_text.delete("1.0", tk.END)
            self.preview_text.insert(tk.END, text)
        except Exception as e:
            self.preview_text.delete("1.0", tk.END)
            self.preview_text.insert(tk.END, f"预览失败: {e}")

    def send_current_payload(self):
        try:
            if not self.connected or not self.client:
                messagebox.showwarning("尚未连接", "请先连接 MQTT")
                return

            topic, payload = self.build_payload()

            # MQTT报文通常发送紧凑JSON
            json_str = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            self.client.publish(topic, json_str)

            self.write_log(f"已发送到 {topic}:")
            self.write_log(json.dumps(payload, ensure_ascii=False, indent=4))
            self.preview_payload()
        except Exception as e:
            messagebox.showerror("发送失败", str(e))
            self.write_log(f"发送失败: {e}")

    def load_template(self, msg_type):
        self.msg_type_var.set(msg_type)
        self.clear_fields()
        self.preview_payload()

    def write_log(self, message):
        now = datetime.now().strftime("%H:%M:%S")
        line = f"[{now}] {message}\n"

        def append():
            with self.log_lock:
                self.log_text.insert(tk.END, line)
                self.log_text.see(tk.END)

        self.root.after(0, append)


def main():
    root = tk.Tk()
    try:
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
    except Exception:
        pass

    MqttGuiReporter(root)
    root.mainloop()


if __name__ == "__main__":
    main()