# 固定 Excel 单证 v1

下载 invoice-v1.xlsx / packing-list-v1.xlsx，在任务详情勾选“固定 Excel 单证 v1”，选择对应类型后上传并解析。不同于 shipment-v1 三工作表订单导入；此入口不创建订单，不执行 OCR 或模型。

工作表顺序固定为 `单证`、`_template`。`单证!A1` 为 `invoice-v1` 或 `packing-list-v1`；`_template!A1` 分别为 `wm-document-invoice-v1` / `wm-document-packing_list-v1`。不得改动版本、字段名、工作表、列顺序或添加布局外内容。

单证 A2:A8 为字段名，B2:B8 填值：

| 行 | invoice-v1 | packing-list-v1 |
| --- | --- | --- |
| 2 | document_number | document_number |
| 3 | date | date |
| 4 | seller | shipper |
| 5 | buyer | consignee |
| 6 | currency | package_count |
| 7 | trade_basis | gross_weight |
| 8 | total_amount | net_weight |

第9行固定列名，明细从第10行开始：

| 列 | invoice-v1 | packing-list-v1 |
| --- | --- | --- |
| A | sku | sku |
| B | description | description |
| C | unit | unit |
| D | quantity | quantity |
| E | unit_price | package_number |
| F | line_amount | packing_quantity |
| G/H/I | 不适用 | length/width/height，可留空 |

数量 D10、单价 E10、行金额 F10 是发票第一条明细。装箱单 E/F 分别为箱号/装箱数，不适用价格及金额。重量 kg，尺寸 cm，箱数 carton，数量单位明确填写 pcs/件 或 carton/箱。日期 YYYY-MM-DD。编号用文本保留前导零；数值使用有限十进制字符串，不填写千分符、货币符号或公式。金额每行 ROUND_HALF_UP 到分再合计；币种/贸易口径不同不隐式换汇。

空模板保留空值；缺失字段不会补零或空字符串，会在审核中报告。公式、宏、外链、加密、未知布局以及超出共享 ZIP/XML/资源限制的文件拒绝。单文件20 MiB、解压50 MiB、共享数据行5000；实际坐标及展开预算沿用 runbook 的安全边界。

`*-example.xlsx` 是与“复制正常运输案例”一致的合成演示输入；`invoice-v1-difference.xlsx` 刻意把 F10 改成20.11，可定位、人工修订为20.10并重审。模板/示例不是冻结验收样本。冻结 development 的旧布局仅 hash 白名单可进入离线评测，不是新业务模板；原样本及 gold 不修改。
