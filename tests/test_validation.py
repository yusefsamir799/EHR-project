"""Plausibility and length checks for the patient form (server side).

Idea: a medical record must hold values that are physically possible,
but it must NOT reject values that are abnormal yet real (a hypertensive
crisis of 230/130 is a real reading that a doctor has to be able to save).
So every rule has a "rejected" test and a "still accepted" boundary test.
"""

import re

import pytest

import app as ehr

from test_crud import app, doc_a, create_patient, rows  # noqa: F401  (fixtures)


def saved(app):
    return len(rows(app, "SELECT id FROM patients"))


# ---------------------------------------------------------------- rejected
@pytest.mark.parametrize(
    "changes",
    [
        pytest.param(
            {"bp_sys": "100", "bp_dia": "120"}, id="sys-below-dia"
        ),  # systolic lower than diastolic
        pytest.param(
            {"bp_sys": "120", "bp_dia": "120"}, id="sys-equals-dia"
        ),  # systolic equal to diastolic
        pytest.param(
            {"bp_sys": "120", "bp_dia": ""}, id="only-sys"
        ),  # only half a reading
        pytest.param(
            {"bp_sys": "", "bp_dia": "80"}, id="only-dia"
        ),  # only half a reading
        pytest.param(
            {"dob": "1850-01-01"}, id="dob-1850"
        ),  # older than any living person
        pytest.param(
            {"weight_kg": "nan"}, id="weight-nan"
        ),  # "not a number" passes float()
        pytest.param({"height_cm": "inf"}, id="height-inf"),  # infinity
        pytest.param(
            {"heart_rate": "72.5"}, id="pulse-decimal"
        ),  # whole number expected
        pytest.param(
            {"bp_sys": "120.9"}, id="sys-decimal"
        ),  # would be silently cut to 120
        pytest.param({"first_name": "A" * 101}, id="first-name-101"),  # name too long
        pytest.param({"last_name": "B" * 101}, id="last-name-101"),
        pytest.param(
            {"phone": "call me maybe"}, id="phone-letters"
        ),  # letters in a phone number
        pytest.param({"phone": "1" * 31}, id="phone-31"),  # phone too long
        pytest.param(
            {"insurance_no": "X" * 31}, id="insurance-31"
        ),  # insurance number too long
        pytest.param(
            {"medical_history": "x" * 2001}, id="history-2001"
        ),  # textarea too long
        pytest.param({"medications": "x" * 2001}, id="medications-2001"),
        pytest.param({"lab_results": "x" * 2001}, id="lab-2001"),
        pytest.param({"billing_info": "x" * 2001}, id="billing-2001"),
        pytest.param(
            {"image_caption": "x" * 201}, id="caption-201"
        ),  # caption too long
        pytest.param(
            {"billing_status": "free"}, id="billing-unknown"
        ),  # not a dropdown option
    ],
)
def test_implausible_or_too_long_is_rejected(app, doc_a, changes):
    create_patient(doc_a, **changes)
    assert saved(app) == 0


# ---------------------------------------------------------------- accepted
@pytest.mark.parametrize(
    "changes",
    [
        pytest.param(
            {"bp_sys": "230", "bp_dia": "130"}, id="bp-230-130"
        ),  # hypertensive crisis: real value
        pytest.param(
            {"bp_sys": "", "bp_dia": ""}, id="no-bp"
        ),  # no reading at all is fine
        pytest.param({"dob": "1900-01-01"}, id="dob-1900"),  # lower boundary
        pytest.param({"heart_rate": "72"}, id="pulse-72"),
        pytest.param({"weight_kg": "72,5"}, id="weight-comma"),  # German decimal comma
        pytest.param(
            {"first_name": "A" * 100}, id="first-name-100"
        ),  # exactly the limit
        pytest.param(
            {"phone": "+49 (991) 3615-0"}, id="phone-real"
        ),  # real phone format
        pytest.param({"insurance_no": "A123456780"}, id="kvnr"),  # German KVNR format
        pytest.param(
            {"medical_history": "x" * 2000}, id="history-2000"
        ),  # exactly the limit
        pytest.param({"image_caption": "x" * 200}, id="caption-200"),
        pytest.param({"billing_status": "paid"}, id="billing-paid"),
        pytest.param(
            {"billing_status": ""}, id="billing-empty"
        ),  # not sent: default "open"
    ],
)
def test_plausible_boundary_values_are_accepted(app, doc_a, changes):
    r = create_patient(doc_a, **changes)
    assert r.status_code == 302
    assert saved(app) == 1


# ------------------------------------------------- several invalid vital signs
def test_all_invalid_vital_signs_are_reported(app, doc_a):
    r = create_patient(doc_a, weight_kg="900", heart_rate="72.5")
    html = r.get_data(as_text=True)
    assert "Weight (kg): 900 is not valid." in html
    assert "Heart rate (bpm): 72.5 is not valid." in html
    assert saved(app) == 0


def test_typed_vital_signs_are_kept_after_an_error(app, doc_a):
    r = create_patient(
        doc_a, weight_kg="900", height_cm="170", bp_sys="120", bp_dia="80"
    )
    html = r.get_data(as_text=True)
    assert 'value="900"' in html  # the wrong value stays, so it can be corrected
    assert 'value="170.0"' in html  # correct values are not lost (height is a decimal)
    assert 'value="120"' in html
    assert 'value="80"' in html


# --------------------------------------------- browser limits for vital signs (task 25)
# The form gives the browser the same limits the server uses (VITAL_LIMITS in app.py).
# The browser check is only a convenience: it can be bypassed, so the server check stays.
def field_tag(html, name):
    return re.search(rf'<input[^>]*name="{name}"[^>]*>', html).group(0)


@pytest.mark.parametrize(
    "field", ["weight_kg", "height_cm", "bp_sys", "bp_dia", "heart_rate"]
)
def test_vital_field_has_browser_limits(app, doc_a, field):
    tag = field_tag(doc_a.get("/patients/new").get_data(as_text=True), field)
    lo, hi = ehr.VITAL_LIMITS[field]
    assert 'type="number"' in tag
    assert f'min="{lo}"' in tag and f'max="{hi}"' in tag


@pytest.mark.parametrize("field", ["bp_sys", "bp_dia", "heart_rate"])
def test_whole_number_fields_use_step_1(app, doc_a, field):
    assert 'step="1"' in field_tag(
        doc_a.get("/patients/new").get_data(as_text=True), field
    )


@pytest.mark.parametrize("field", ["weight_kg", "height_cm"])
def test_decimal_fields_accept_any_decimals(app, doc_a, field):
    # step="any": a stored value like 72.55 must not block saving an unrelated edit
    assert 'step="any"' in field_tag(
        doc_a.get("/patients/new").get_data(as_text=True), field
    )


def test_vital_fields_have_a_browser_message(app, doc_a):
    html = doc_a.get("/patients/new").get_data(as_text=True)
    for lo, hi in ehr.VITAL_LIMITS.values():
        assert f"between {lo} and {hi}" in html
