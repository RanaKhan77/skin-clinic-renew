"""An invented copy of the current application's table structure (F-05-T08; tech spec #36 §Testing).

A ``sqlite3`` file with the table names of Master PRD Appendix A.4 and, for the tables the tests
fill, column names from Appendix A.1. Every row is invented: names like "Invented Clinic 1",
sentinel values for the secrets (``SENTINEL-PW-7731``, ``SENTINEL-KEY-2290``). Nothing comes from
the current application or its database. ``SqliteReader`` records every column list it serves.
"""

import sqlite3
from pathlib import Path
from typing import Any

from app.modules.migration.inventory import DATA_TABLES, EMPTY_TABLES
from app.modules.migration.source import SqliteReader

PASSWORD_SENTINEL = "SENTINEL-PW-7731"
PASSWORD_SENTINEL_2 = "SENTINEL-PW-8842"
API_KEY_SENTINEL = "SENTINEL-KEY-2290"

ADDED_BY = 7  # tbl_Login.uid of the invented user


def _stamp(day: str) -> str:
    return f"{day} 10:00:00"


# Invented rows of the A.1 masters of 9.13.2 and 9.13.6 to 9.13.12 (F-05-T3). Each table shows one
# rule: an inactive source value, a value that breaks a rule, an empty required name, a code that
# points to a missing master, the 1 January 1900 placeholder and a text date that cannot be read.
MASTER_ROWS: dict[str, list[dict[str, Any]]] = {
    # 9.13.2: last numbers; branch 2 and 3 rows have no branch in the new system (listed, not loaded).
    "Tbl_Codes": [
        {"Ruby_CodeName": name, "Ruby_CodeValue": value, "branchid": branch}
        for name, value, branch in (
            ("PatientId", 1520, 1),
            ("BillNo", 340, 1),
            ("BillNoPharma", 210, 1),
            ("BillNoCons", 12, 1),
            ("BillNoConsPharma", 3, 1),
            ("TransId", 900, 1),
            ("TransId", 5, 2),
            ("TransId", 7, 3),
            ("PurchaseCode", 77, 1),
            ("PharItemCode", 300, 1),
            ("EmpId", 15, 1),
            ("BrandCode", 70, 1),
        )
    ],
    # 9.13.6: categories proposed by keyword; the last one matches no keyword.
    "tbl_Treatment": [
        {
            "tid": tid,
            "tname": name,
            "tdescription": f"Invented description {tid}",
            "tcost": cost,
            "type": kind,
            "hsncode": "999722",
            "duration": duration,
        }
        for tid, name, cost, kind, duration in (
            (1, "Invented Upper Lip Laser", "1250.50", "Cosmetic", 30),
            (2, "Invented Yellow Peel", "2000", "Cosmetic", 45),
            (3, "Invented Fat-loss Injection", "3500.75", "Medical", 20),
            (4, "Invented Pending Amount", "0", "Cosmetic", None),
            (5, "Invented Mystery Service", "100.00", "Cosmetic", 15),
        )
    ],  # fmt: skip
    # 9.13.7: the cess type is loaded inactive.
    "Tbl_Tax": [
        {
            "id": 1,
            "taxtype": "Medical",
            "cgstper": "0",
            "sgstper": "0",
            "status": "Active",
            "addedby": ADDED_BY,
            "addedon": _stamp("2024-04-01"),
        },
        {
            "id": 2,
            "taxtype": "Cosmetic",
            "cgstper": "9",
            "sgstper": "9",
            "status": "Active",
            "addedby": ADDED_BY,
            "addedon": _stamp("2024-04-01"),
        },
        {
            "id": 3,
            "taxtype": "Cosmetic Cess",
            "cgstper": "9.5",
            "sgstper": "9.5",
            "status": "Active",
            "addedby": ADDED_BY,
            "addedon": _stamp("2024-04-01"),
        },
    ],  # fmt: skip
    # 9.13.8
    "tbl_Agent": [
        {
            "id": 1,
            "name": "Invented Agent One",
            "agenttype": "Invented Type",
            "address": "2 Invented Road",
            "contactno": "0000000001",
            "contactperson": "Invented Contact",
            "email": "agent1@invented.example",
            "website": "invented.example",
            "compercent": "10",
            "amtper": "Percent",
            "status": "Active",
        },
        {
            "id": 2,
            "name": "Invented Agent Two",
            "agenttype": "",
            "address": "",
            "contactno": "",
            "contactperson": "",
            "email": "",
            "website": "",
            "compercent": "500",
            "amtper": "Amount",
            "status": "Inactive",
        },
    ],  # fmt: skip
    "tbl_CorporateDiscount": [
        {
            "corporateid": 1,
            "corporatename": "Invented Corporate",
            "discountpercent": "12.5",
            "doneby": ADDED_BY,
            "doneon": _stamp("2024-03-01"),
            "status": "Active",
        },
    ],  # fmt: skip
    # "Phone" is also a starting value: it is not seeded a second time.
    "tbl_Enqsource": [
        {"enqsourceid": 1, "enqsourcename": "Invented Newspaper"},
        {"enqsourceid": 2, "enqsourcename": "Phone"},
    ],
    # 9.13.9
    "Tbl_VitalMaster": [
        {"id": 1, "vital": "Invented Weight", "uom": "kg", "status": "Active", "addedby": ADDED_BY},
        {"id": 2, "vital": "Invented Pulse", "uom": "bpm", "status": "Inactive", "addedby": ADDED_BY},
    ],
    "Tbl_Diagnosis": [
        {"did": 1, "dname": "Invented Acne", "status": "Active"},
        {"did": 2, "dname": "Invented Old Rash", "status": "Inactive"},
    ],
    "Tbl_DocumentType": [{"id": 1, "doctype": "Invented Report", "typefor": "Patient"}],
    "Tbl_Questionnaire": [{"qid": 1, "question": "Invented question one?", "type": "Selective"}],
    "tbl_LabCategory": [{"id": 1, "category": "Invented Blood Tests"}],
    # The second test points to a category that does not exist (an inactive legacy category); its
    # date cannot be read (listed), the first carries the 1 January 1900 placeholder (empty).
    "tbl_Labtest": [
        {
            "testid": 1,
            "testname": "Invented Count",
            "description": "Invented description",
            "labamount": "150.25",
            "billingamount": "300",
            "normalvalue": "Invented range",
            "category": 1,
            "doneby": ADDED_BY,
            "doneon": "1900-01-01 00:00:00",
            "status": "Active",
        },
        {
            "testid": 2,
            "testname": "Invented Profile",
            "description": "",
            "labamount": "",
            "billingamount": "450.50",
            "normalvalue": "",
            "category": 5,
            "doneby": ADDED_BY,
            "doneon": "31/13/2024",
            "status": "Active",
        },
    ],  # fmt: skip
    # 9.13.10
    "Tbl_TradingCategory": [
        {
            "Ruby_TradingCategoryCode": 1,
            "Ruby_TradingCategoryName": "Invented Cream",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-01-05"),
        },
        {
            "Ruby_TradingCategoryCode": 2,
            "Ruby_TradingCategoryName": "Invented Tablet",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-01-05"),
        },
    ],  # fmt: skip
    "tbl_Category": [{"catid": 1, "catname": "INVENTED CREAM"}],
    "Tbl_Brand": [
        {
            "Ruby_BrandCode": 1,
            "Ruby_BrandName": "Invented Brand A",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-01-05"),
        },
        {
            "Ruby_BrandCode": 2,
            "Ruby_BrandName": "",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-01-05"),
        },
    ],  # fmt: skip
    "Tbl_Uom": [
        {
            "Ruby_UomCode": 1,
            "Ruby_UomName": "Invented Tube",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-01-05"),
        },
        {
            "Ruby_UomCode": 2,
            "Ruby_UomName": "Invented Strip",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-01-05"),
        },
    ],  # fmt: skip
    "Tbl_Shelf": [
        {
            "id": 1,
            "shelfno": "Invented Shelf 1",
            "addedby": ADDED_BY,
            "addedon": _stamp("2023-01-05"),
            "status": "Active",
        },
    ],  # fmt: skip
    "Tbl_Drug": [{"id": 1, "dname": "Invented Generic A", "status": "Active"}],
    # The second item: hidden (inactive), a brand code with no brand, an unmatched generic name and
    # shelf, and a rate in Tbl_ItemRate that differs from its purchase rate.
    "Tbl_Item": [
        {
            "Ruby_ItemCode": "IT001",
            "Ruby_ItemName": "Invented Cream 1",
            "Ruby_CategoryCode": 1,
            "Ruby_BrandCode": 1,
            "Ruby_UomCode": 1,
            "purchaseuom": 1,
            "noinstrips": "1",
            "Ruby_ReorderQuantity": "5",
            "Ruby_SalesMargin": "20.5",
            "Ruby_PurchaseRate": "12.35",
            "Ruby_Hsncode": "3304",
            "Ruby_Gstper": "18",
            "Ruby_BarCode": "INV0001",
            "Ruby_HiddenStatus": "No",
            "drugname": "Invented Generic A",
            "pattern": "1-0-1",
            "noofdays": 5,
            "notes": "Invented note",
            "shelfno": "Invented Shelf 1",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-02-01"),
        },
        {
            "Ruby_ItemCode": "IT002",
            "Ruby_ItemName": "Invented Tablet 2",
            "Ruby_CategoryCode": 2,
            "Ruby_BrandCode": 99,
            "Ruby_UomCode": 2,
            "purchaseuom": 2,
            "noinstrips": "10",
            "Ruby_ReorderQuantity": "2",
            "Ruby_SalesMargin": "15",
            "Ruby_PurchaseRate": "10.00",
            "Ruby_Hsncode": "3004",
            "Ruby_Gstper": "12",
            "Ruby_BarCode": "",
            "Ruby_HiddenStatus": "Yes",
            "drugname": "Invented Unlisted Generic",
            "pattern": "",
            "noofdays": None,
            "notes": "",
            "shelfno": "Invented Shelf 9",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-02-01"),
        },
    ],  # fmt: skip
    "Tbl_ItemRate": [
        {"Ruby_ItemId": "IT001", "Ruby_Rate": "12.35"},
        {"Ruby_ItemId": "IT002", "Ruby_Rate": "9.99"},
    ],
    "tbl_Material": [
        {
            "matid": 1,
            "matname": "Invented Gauze",
            "matuom": 1,
            "matrate": "2.50",
            "matbrand": 1,
            "matdate": "2016-01-01",
            "status": "Active",
            "avqty": 10,
        },
    ],  # fmt: skip
    # 9.13.11: the second supplier's GSTIN has the wrong form, and its place code has no place.
    "Tbl_TradingSupplier": [
        {
            "Ruby_TradingSupplierCode": 1,
            "Ruby_SupplierName": "Invented Supplier One",
            "Ruby_Type": "Invented Wholesale",
            "Ruby_LedgerName": "Invented Ledger One",
            "Ruby_Address": "3 Invented Lane",
            "Ruby_PlaceCode": 1,
            "Ruby_StateCode": 1,
            "Ruby_CountryCode": 1,
            "Ruby_Phone": "0000000002",
            "Ruby_EmailId": "s1@invented.example",
            "Ruby_ContactPerson": "Invented Person",
            "Ruby_ContactPersonMobNo": "0000000003",
            "Ruby_CreditPeriod": 30,
            "Ruby_Gstinno": "32ABCDE1234F1Z5",
            "Ruby_Panno": "ABCDE1234F",
            "Ruby_Cstno": "CST-INV-1",
            "Ruby_Tinno": "",
            "Ruby_CustomerStatus": "No",
            "Ruby_CustomerCode": "",
            "outstandingamt": "1500.00",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-03-01"),
        },
        {
            "Ruby_TradingSupplierCode": 2,
            "Ruby_SupplierName": "Invented Supplier Two",
            "Ruby_Type": "",
            "Ruby_LedgerName": "",
            "Ruby_Address": "",
            "Ruby_PlaceCode": 77,
            "Ruby_StateCode": 1,
            "Ruby_CountryCode": 1,
            "Ruby_Phone": "",
            "Ruby_EmailId": "",
            "Ruby_ContactPerson": "",
            "Ruby_ContactPersonMobNo": "",
            "Ruby_CreditPeriod": 0,
            "Ruby_Gstinno": "INVALID",
            "Ruby_Panno": "",
            "Ruby_Cstno": "",
            "Ruby_Tinno": "",
            "Ruby_CustomerStatus": "Yes",
            "Ruby_CustomerCode": "C-INV-2",
            "outstandingamt": "0",
            "Ruby_DoneBy": ADDED_BY,
            "Ruby_TimeStamp": _stamp("2023-03-01"),
        },
    ],  # fmt: skip
    "Tbl_Place": [
        {"Ruby_PlaceCode": 1, "Ruby_PlaceName": "Invented Town", "Ruby_TimeStamp": _stamp("2023-01-01")}
    ],
    "Tbl_State": [
        {"Ruby_StateCode": 1, "Ruby_StateName": "Invented State", "Ruby_TimeStamp": _stamp("2023-01-01")}
    ],
    "Tbl_Country": [
        {
            "Ruby_CountryCode": 1,
            "Ruby_CountryName": "Invented Country",
            "Ruby_TimeStamp": _stamp("2023-01-01"),
        }
    ],
    "Tbl_City": [
        {"Ruby_CityCode": 1, "Ruby_CityName": "Invented City", "Ruby_TimeStamp": _stamp("2023-01-01")}
    ],
    # 9.13.12: expense heads and templates wait for their features (archive only).
    "tbl_ExpenseHead": [
        {"id": 1, "head": "Invented Petty", "type": "Expense", "branchid": 1, "outstandingamt": "0"}
    ],
    "tbl_CommunicationSettings": [
        {"id": i, "type": kind, "value": value, "status": 1, "branchid": 1}
        for i, (kind, value) in enumerate(
            (
                ("clinicname", "Invented Skin Studio"),
                ("frontdeskno", "0000000004"),
                ("appemail", "desk@invented.example"),
                ("msgcopyno", "0000000005"),
                ("apptscheduled", "INV-TEMPLATE-1"),
            ),
            start=1,
        )
    ],
}

# History tables (F-22): only single columns are read from them, as distinct values with counts
# (value maps), and the distinct lines of deleted treatments.
HISTORY_ROWS: dict[str, list[dict[str, Any]]] = {
    "Tbl_PaymentDetails": [
        {"id": i, "mode": mode, "amount": "100"}
        for i, mode in enumerate(["Cash", "Cash", " cash", "CARD", "NIL", "NIL", " upi "], start=1)
    ],
    "Tbl_PatientBills": [
        {"id": i, "billtype": kind, "netamount": "100"}
        for i, kind in enumerate(["Consultation", "Consultation", "Procedure", "Pharmacy"], start=1)
    ],
    "Tbl_PatientBillsConsumables": [{"id": 1, "netamount": "50"}],
    "Tbl_AppointmentEntry": [
        {"id": 1, "appointmenttype": "Consultation", "pname": "Invented Caller 1"},
        {"id": 2, "appointmenttype": "Invented Review", "pname": "Invented Caller 2"},
    ],
    "Tbl_Purchase": [
        {"id": 1, "purchasetype": "Invented For Sale"},
        {"id": 2, "purchasetype": "Invented Consumables"},
    ],
    "Tbl_PurchaseDetails": [{"id": 1, "purchasetype": "Invented For Sale"}],
    "Tbl_WalkInPatient": [{"id": 1, "gender": "Female", "pname": "Invented Walk-in"}],
    # Treatments 901 and 902 are no longer in tbl_Treatment (deleted): they become inactive
    # treatments from their lines' distinct name, type, HSN and rate.
    "Tbl_OPTreatment": [
        {
            "id": i,
            "tid": tid,
            "tname": name,
            "type": "Cosmetic",
            "hsncode": "999722",
            "rate": rate,
            "patientid": i,
        }
        for i, (tid, name, rate) in enumerate(
            (
                (1, "Invented Upper Lip Laser", "1250.50"),
                (901, "Invented Old Peel", "800.00"),
                (901, "Invented Old Peel", "800.00"),
                (901, "Invented Old Peel", "750.00"),
                (902, "Invented Old Facial", "1500.00"),
            ),
            start=1,
        )
    ],  # fmt: skip
    # 9.14.12 (F-22 loads the answers; F-07-T3 reads only the question key and the answer value of the
    # choice questions, as the options of version 1). The patient and user columns hold sentinels
    # that must never be selected.
    "Tbl_QuestionnaireAnswers": [
        {
            "id": 1,
            "patientid": "SENTINEL-PATIENT-4410",
            "qid": 1,
            "answer": "Invented Yes",
            "addedby": ADDED_BY,
        },
        {
            "id": 2,
            "patientid": "SENTINEL-PATIENT-4410",
            "qid": 1,
            "answer": "Invented No",
            "addedby": ADDED_BY,
        },
    ],  # fmt: skip
}


# --- The invented questionnaire (F-07-T3; tech spec #70 §Testing T3) ---------------------------------
# 25 invented questions: 17 ``Selective`` (single choice; one with an empty text) and 8 free text
# (7 ``descriptive`` and one with a type the loader does not know). The keys are not contiguous and
# not in order, so the order of the keys (numeric) decides the order of the questions. Type values
# carry odd spacing and case, which the loader normalises.
FREE_TEXT_SENTINEL = "SENTINEL-FREE-TEXT-9931"
PATIENT_SENTINEL = "SENTINEL-PATIENT-4410"
Q_MERGED, Q_LONG, Q_CAPPED, Q_NO_ANSWERS, Q_EMPTY_TEXT = 3, 5, 8, 12, 20
Q_DESCRIPTIVE, Q_UNKNOWN = 40, 41
LONG_VALUE = "Invented " + "x" * 200  # over the 200-character option cap
_SELECTIVE = (
    1,
    2,
    Q_MERGED,
    4,
    Q_LONG,
    6,
    7,
    Q_CAPPED,
    9,
    10,
    11,
    Q_NO_ANSWERS,
    13,
    14,
    15,
    16,
    Q_EMPTY_TEXT,
)
_DESCRIPTIVE = (Q_DESCRIPTIVE, 42, 43, 44, 45, 46, 47)
QUESTIONNAIRE_ROWS: list[dict[str, Any]] = sorted(
    [
        {
            "qid": qid,
            "question": "" if qid == Q_EMPTY_TEXT else f"Invented choice question {qid}?",
            "type": (" selective ", "SELECTIVE", "Selective")[qid % 3],
        }
        for qid in _SELECTIVE
    ]
    + [
        {
            "qid": qid,
            "question": f"Invented free-text question {qid}?",
            "type": ("descriptive", "Descriptive ")[qid % 2],
        }
        for qid in _DESCRIPTIVE
    ]
    + [{"qid": Q_UNKNOWN, "question": "Invented scale question?", "type": "Invented Scale"}],
    key=lambda row: str(row["qid"]),  # stored in text order: the loader orders the keys as numbers
)  # fmt: skip


def _answers() -> list[dict[str, Any]]:
    values: list[tuple[int, Any]] = []
    for qid in _SELECTIVE:
        if qid in (Q_NO_ANSWERS, Q_EMPTY_TEXT):
            continue
        values += [(qid, "Invented Often"), (qid, "Invented Never"), (qid, "Invented Never")]
    # Spellings equal after trimming and case-folding are one option (the most frequent spelling
    # is kept); empty values are skipped.
    values += [
        (Q_MERGED, v)
        for v in (
            "Invented  Rarely",
            "Invented Rarely",
            " invented rarely ",
            "INVENTED RARELY",
            "",
            "   ",
            None,
        )
    ]
    values += [(Q_LONG, LONG_VALUE)]
    values += [(Q_CAPPED, f"Invented Value {n:02d}") for n in range(1, 56)]  # 57 distinct with the two above
    values += [(qid, f"{FREE_TEXT_SENTINEL} invented text {qid}") for qid in (*_DESCRIPTIVE, Q_UNKNOWN)]
    return [
        {"id": i, "patientid": PATIENT_SENTINEL, "qid": qid, "answer": value, "addedby": ADDED_BY}
        for i, (qid, value) in enumerate(values, start=1)
    ]


QUESTIONNAIRE_ANSWERS: list[dict[str, Any]] = _answers()
QUESTIONNAIRE = {"Tbl_Questionnaire": QUESTIONNAIRE_ROWS, "Tbl_QuestionnaireAnswers": QUESTIONNAIRE_ANSWERS}


# Invented rows of a few A.1 tables (column names from Appendix A.1).
ROWS: dict[str, list[dict[str, Any]]] = {
    "tbl_Hospital": [
        {
            "projectid": 1,
            "projectname": "Invented Skin Studio",
            "photopath": "invented/logo.png",
            "projecttype": "Skin clinic",
            "branchcode": "INV",
            "address": "1 Invented Street",
            "billheader": "Invented header line 1",
            "billheader1": "Invented header line 2",
            "billyearprefix": "2026-27",
            "pharmacyseperatebillseries": "Yes",
            "pharmacygststatus": "No",
            "paymentheadmandatory": "No",
            "idate": "2020-01-01",
            "storageingb": 5,
        }
    ],
    "Tbl_Department": [
        {"id": 1, "department": "Invented Dermatology", "paymentheadstatus": 1},
        {"id": 2, "department": "Invented Pharmacy", "paymentheadstatus": 0},
    ],
    # 9.13.3: user types become roles; "Admin" and "Doctor" match seeded roles, the third does not.
    "tbl_Usertype": [
        {"utypeid": 1, "utype": "Admin"},
        {"utypeid": 2, "utype": "Doctor"},
        {"utypeid": 3, "utype": "Invented Desk Role"},
    ],
    "tbl_Login": [
        {
            "uid": 7,
            "username": "invented.user",
            "name": "Invented User",
            "usertype": 1,
            "status": "Active",
            "photopath": "",
            "lastlog": "2026-01-02 10:00:00",
            "docid": 0,
            "docname": "",
            "branchid": 1,
            "employeestatus": "No",
            "empid": "",
            "password": PASSWORD_SENTINEL,
        },
        {
            "uid": 8,
            "username": "invented.doctor",
            "name": "Invented Doctor One",
            "usertype": 2,
            "status": "Active",
            "photopath": "",
            "lastlog": "1900-01-01 00:00:00",
            "docid": 1,
            "docname": "Invented Doctor One",
            "branchid": 1,
            "employeestatus": "Yes",
            "empid": "E-INV-8",
            "password": PASSWORD_SENTINEL_2,
        },
        {
            "uid": 9,
            "username": "invented.desk",
            "name": "Invented Desk",
            "usertype": 3,
            "status": "Inactive",
            "photopath": "",
            "lastlog": "",
            "docid": 0,
            "docname": "",
            "branchid": 1,
            "employeestatus": "No",
            "empid": "",
            "password": "",
        },
    ],
    # 9.13.5: the second doctor's fee breaks a rule (negative), so it is loaded inactive and listed.
    "Tbl_Doctor": [
        {
            "id": 1,
            "docname": "Invented Doctor One",
            "designation": "Invented Consultant",
            "department": 1,
            "consultationcharge": "500.00",
            "freeconsdays": 7,
            "regfees": "100.50",
            "regduration": 365,
            "conscomsn": "10.5",
            "procecomsn": "5",
            "photopath": "",
            "addedby": 7,
            "addedon": "2025-05-01 09:30:00",
            "branchid": 1,
        },
        {
            "id": 2,
            "docname": "Invented Doctor Two",
            "designation": "",
            "department": 2,
            "consultationcharge": "-5.00",
            "freeconsdays": 0,
            "regfees": "0",
            "regduration": 0,
            "conscomsn": "0",
            "procecomsn": "0",
            "photopath": "",
            "addedby": 7,
            "addedon": "2025-05-02 09:30:00",
            "branchid": 1,
        },
    ],
    "Tbl_AppointmentSettings": [
        {
            "id": 1,
            "docid": 1,
            "day": "Monday",
            "starttime": "1900-01-01 10:00:00",
            "endtime": "1900-01-01 13:00:00",
            "duration": 15,
            "branchid": 1,
        },
        {
            "id": 2,
            "docid": 1,
            "day": "Thursday",
            "starttime": "16:00",
            "endtime": "18:30",
            "duration": 20,
            "branchid": 1,
        },
    ],
    # 9.13.7: 7.5 is not a valid GST rate (loaded inactive and listed); 5 is inactive in the source.
    "Tbl_GSTper": [
        {"id": 1, "gstpercent": "12.00", "status": "Active"},
        {"id": 2, "gstpercent": "18.00", "status": "Active"},
        {"id": 3, "gstpercent": "7.50", "status": "Active"},
        {"id": 4, "gstpercent": "5.00", "status": "Inactive"},
    ],
    "Tbl_ApiSettings": [
        {
            "id": 1,
            "type": "Invented provider",
            "apiurl": "https://invented.example",
            "enable": 0,
            "apikey": API_KEY_SENTINEL,
        }
    ],
    # A history table (F-22): only the gender column is read, for the value map.
    "Tbl_Patient": [
        {"id": i, "gender": g, "pname": f"Invented Patient {i}", "reference": r}
        for i, (g, r) in enumerate(
            [
                ("Female", "Phone"),
                (" female ", ""),
                ("Male", "Invented Friend"),
                ("", ""),
                ("Invented other", "phone"),
                ("Male", None),
            ],
            start=1,
        )
    ],
    **MASTER_ROWS,
    **HISTORY_ROWS,
    "aspnet_SchemaVersions": [{"Feature": "common", "CompatibleSchemaVersion": "1"}],
}


def build(
    path: Path,
    *,
    rows: dict[str, list[dict[str, Any]]] | None = None,
    extra_tables: dict[str, list[dict[str, Any]]] | None = None,
    drop: tuple[str, ...] = (),
    empty_rows: dict[str, int] | None = None,
) -> Path:
    """Write the invented source to ``path``. ``rows`` replaces the default rows of a table,
    ``extra_tables`` adds tables outside A.4, ``drop`` leaves registry tables out and
    ``empty_rows`` puts n rows into a table A.4 lists as empty."""
    data = {**ROWS, **(rows or {}), **(extra_tables or {})}
    con = sqlite3.connect(path)
    try:
        names = [n for n, _ in DATA_TABLES] + list(EMPTY_TABLES) + ["aspnet_SchemaVersions", "aspnet_Users"]
        names += [n for n in data if n not in names]
        for name in names:
            if name in drop:
                continue
            table_rows = data.get(name, [])
            columns = list(table_rows[0]) if table_rows else ["id"]
            con.execute(f"CREATE TABLE [{name}] ({', '.join(f'[{c}]' for c in columns)})")
            for row in table_rows:
                con.execute(
                    f"INSERT INTO [{name}] VALUES ({', '.join('?' for _ in columns)})",  # noqa: S608 invented names
                    [row.get(c) for c in columns],
                )
            for i in range((empty_rows or {}).get(name, 0)):
                con.execute(f"INSERT INTO [{name}] ([id]) VALUES (?)", (i + 1,))  # noqa: S608 invented names
        con.commit()
    finally:
        con.close()
    return path


def reader(path: Path, *, read_only: bool = True) -> SqliteReader:
    return SqliteReader(str(path), read_only=read_only)
