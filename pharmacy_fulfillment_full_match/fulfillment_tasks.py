from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional


@dataclass
class PrescriptionOrder:
    order_id: str
    customer_id: str
    prescription_id: str
    medicines: Dict[str, int]
    doctor_license: str
    patient_age: int
    delivery_address: str
    insurance_provider: Optional[str] = None
    insurance_policy: Optional[str] = None
    payment_token: Optional[str] = None
    status: str = "NEW"
    notes: List[str] = field(default_factory=list)
    tracking_code: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)


def receive_prescription_order(raw_payload: dict) -> PrescriptionOrder:
    """Receive a customer prescription order and convert the submitted request into an internal order record."""
    order = PrescriptionOrder(
        order_id=raw_payload["order_id"],
        customer_id=raw_payload["customer_id"],
        prescription_id=raw_payload["prescription_id"],
        medicines=raw_payload.get("medicines", {}),
        doctor_license=raw_payload.get("doctor_license", ""),
        patient_age=int(raw_payload.get("patient_age", 0)),
        delivery_address=raw_payload.get("delivery_address", ""),
        insurance_provider=raw_payload.get("insurance_provider"),
        insurance_policy=raw_payload.get("insurance_policy"),
        payment_token=raw_payload.get("payment_token"),
    )
    order.status = "PRESCRIPTION_ORDER_RECEIVED"
    order.notes.append("Prescription order received from customer portal")
    return order


def validate_prescription_format(order: PrescriptionOrder) -> bool:
    """Validate the prescription format by checking patient identity, doctor license, medicine list, and dosage quantities."""
    has_customer = bool(order.customer_id and order.prescription_id)
    has_doctor = len(order.doctor_license.strip()) >= 6
    has_medicines = bool(order.medicines) and all(quantity > 0 for quantity in order.medicines.values())
    is_valid = has_customer and has_doctor and has_medicines
    order.status = "PRESCRIPTION_FORMAT_VALID" if is_valid else "PRESCRIPTION_FORMAT_INVALID"
    return is_valid


def contact_customer_for_clarification(order: PrescriptionOrder) -> str:
    """Contact the customer when the prescription is incomplete, unreadable, or missing required information."""
    message = f"Order {order.order_id} needs clarification before the pharmacy can continue."
    order.notes.append(message)
    order.status = "WAITING_FOR_CUSTOMER_CLARIFICATION"
    return message


def check_customer_eligibility(order: PrescriptionOrder) -> bool:
    """Check whether the customer is eligible to receive the requested medicine based on age and medicine restrictions."""
    restricted_medicines = {"tramadol", "zolpidem", "codeine"}
    contains_restricted = any(medicine.lower() in restricted_medicines for medicine in order.medicines)
    eligible = not (contains_restricted and order.patient_age < 21)
    order.status = "CUSTOMER_ELIGIBLE" if eligible else "CUSTOMER_NOT_ELIGIBLE"
    return eligible


def check_medicine_stock(order: PrescriptionOrder, inventory: dict) -> dict:
    """Check pharmacy inventory to confirm that every requested medicine is available in the required quantity."""
    missing = []
    estimated_price = 0.0
    for medicine, quantity in order.medicines.items():
        record = inventory.get(medicine, {"quantity": 0, "unit_price": 0.0})
        if record.get("quantity", 0) < quantity:
            missing.append(medicine)
        estimated_price += float(record.get("unit_price", 0.0)) * quantity
    order.status = "MEDICINE_STOCK_AVAILABLE" if not missing else "MEDICINE_STOCK_UNAVAILABLE"
    return {"available": not missing, "missing": missing, "estimated_price": round(estimated_price, 2)}


def offer_alternative_medicine(order: PrescriptionOrder, alternatives_catalog: dict, missing_items: list) -> list:
    """Offer alternative medicines to the customer when one or more requested medicines are out of stock."""
    alternatives = [alternatives_catalog[item] for item in missing_items if item in alternatives_catalog]
    order.notes.append(f"Alternative medicine options offered: {alternatives}")
    order.status = "ALTERNATIVE_MEDICINE_OFFERED"
    return alternatives


def obtain_pharmacist_approval(order: PrescriptionOrder, pharmacist_id: str) -> bool:
    """Obtain pharmacist approval before dispensing the prescription order."""
    approved = bool(pharmacist_id and order.doctor_license and order.medicines)
    order.status = "PHARMACIST_APPROVED" if approved else "PHARMACIST_REVIEW_REJECTED"
    order.notes.append(f"Pharmacist review completed by {pharmacist_id}")
    return approved


def submit_insurance_claim(order: PrescriptionOrder, insurance_api) -> dict:
    """Submit the prescription order to the customer insurance provider and store the claim result."""
    if not order.insurance_provider or not order.insurance_policy:
        result = {"submitted": False, "covered_amount": 0.0, "reason": "No insurance policy supplied"}
    else:
        result = insurance_api.submit_claim(
            provider=order.insurance_provider,
            policy=order.insurance_policy,
            prescription_id=order.prescription_id,
            medicines=order.medicines,
        )
    order.status = "INSURANCE_CLAIM_SUBMITTED"
    order.notes.append(f"Insurance claim result: {result}")
    return result


def process_customer_payment(order: PrescriptionOrder, amount: float, payment_gateway) -> bool:
    """Process the customer payment for the prescription order after insurance handling."""
    if not order.payment_token:
        order.status = "PAYMENT_FAILED"
        return False
    result = payment_gateway.charge(token=order.payment_token, amount=amount, reference=order.order_id)
    order.status = "CUSTOMER_PAYMENT_SUCCESSFUL" if result.approved else "PAYMENT_FAILED"
    return bool(result.approved)


def notify_payment_failure(order: PrescriptionOrder) -> str:
    """Notify the customer that payment failed and explain that the order cannot continue until payment is fixed."""
    message = f"Payment failed for prescription order {order.order_id}. Please update your payment method."
    order.notes.append(message)
    order.status = "PAYMENT_FAILURE_NOTIFIED"
    return message


def cancel_order_and_release_reservation(order: PrescriptionOrder, inventory: dict) -> None:
    """Cancel the prescription order and release any reserved medicine stock after payment failure."""
    for medicine, quantity in order.medicines.items():
        record = inventory.get(medicine)
        if record and record.get("reserved", 0) >= quantity:
            record["reserved"] -= quantity
            record["quantity"] += quantity
    order.status = "ORDER_CANCELLED_AND_RESERVATION_RELEASED"
    order.notes.append("Order cancelled and reserved stock released")


def reserve_medicine_stock(order: PrescriptionOrder, inventory: dict) -> None:
    """Reserve the requested medicine stock so the approved and paid prescription can be fulfilled."""
    for medicine, quantity in order.medicines.items():
        inventory[medicine]["quantity"] -= quantity
        inventory[medicine]["reserved"] = inventory[medicine].get("reserved", 0) + quantity
    order.status = "MEDICINE_STOCK_RESERVED"


def package_prescription_order(order: PrescriptionOrder) -> dict:
    """Package the prescription order with medicine labels, safety instructions, and required handling notes."""
    package = {
        "order_id": order.order_id,
        "prescription_id": order.prescription_id,
        "items": list(order.medicines.keys()),
        "requires_signature": True,
        "safety_leaflet_included": True,
    }
    order.status = "PRESCRIPTION_ORDER_PACKAGED"
    order.notes.append("Prescription order packaged for courier delivery")
    return package


def schedule_courier_delivery(order: PrescriptionOrder, courier_api) -> str:
    """Schedule courier delivery for the packaged prescription order and save the tracking code."""
    shipment = courier_api.create_shipment(
        reference=order.order_id,
        address=order.delivery_address,
        requires_signature=True,
    )
    order.tracking_code = shipment.tracking_code
    order.status = "COURIER_DELIVERY_SCHEDULED"
    return shipment.tracking_code


def notify_customer_with_tracking_details(order: PrescriptionOrder) -> str:
    """Notify the customer with courier tracking details after delivery has been scheduled."""
    message = f"Your prescription order {order.order_id} is scheduled for delivery. Tracking code: {order.tracking_code}."
    order.notes.append(message)
    order.status = "CUSTOMER_NOTIFIED_WITH_TRACKING_DETAILS"
    return message


def generate_compliance_report(order: PrescriptionOrder) -> dict:
    """Generate a compliance report containing prescription, pharmacist approval, delivery, and audit information."""
    report = {
        "order_id": order.order_id,
        "customer_id": order.customer_id,
        "prescription_id": order.prescription_id,
        "doctor_license": order.doctor_license,
        "medicine_count": sum(order.medicines.values()),
        "tracking_code": order.tracking_code,
        "final_status": order.status,
        "created_at": order.created_at.isoformat(),
    }
    order.notes.append("Compliance report generated for audit review")
    return report
