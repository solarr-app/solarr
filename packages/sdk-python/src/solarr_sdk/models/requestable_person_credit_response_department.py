from typing import Literal

RequestablePersonCreditResponseDepartment = Literal["cast", "crew"]

REQUESTABLE_PERSON_CREDIT_RESPONSE_DEPARTMENT_VALUES: set[
    RequestablePersonCreditResponseDepartment
] = {
    "cast",
    "crew",
}


def check_requestable_person_credit_response_department(
    value: str,
) -> RequestablePersonCreditResponseDepartment:
    if value in REQUESTABLE_PERSON_CREDIT_RESPONSE_DEPARTMENT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REQUESTABLE_PERSON_CREDIT_RESPONSE_DEPARTMENT_VALUES!r}"
    )
