export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || 'http://localhost:8000/api/v1';

export const CATEGORIES = [
  { value: 'plumber',     label: 'Plumber',        icon: '🔧' },
  { value: 'electrician', label: 'Electrician',     icon: '⚡' },
  { value: 'chef',        label: 'Chef',            icon: '👨‍🍳' },
  { value: 'labour',      label: 'General Labour',  icon: '🏗️' },
  { value: 'carpenter',   label: 'Carpenter',       icon: '🪚' },
  { value: 'painter',     label: 'Painter',         icon: '🎨' },
  { value: 'cleaner',     label: 'Cleaner',         icon: '🧹' },
  { value: 'mechanic',    label: 'Mechanic',        icon: '🔩' },
  { value: 'gardener',    label: 'Gardener',        icon: '🌿' },
  { value: 'mason',       label: 'Mason',           icon: '🧱' },
];

export const BOOKING_STATUSES = {
  pending:               { label: 'Pending',               class: 'badge--pending' },
  confirmed:             { label: 'Confirmed',             class: 'badge--confirmed' },
  in_progress:           { label: 'In Progress',           class: 'badge--in-progress' },
  awaiting_confirmation: { label: 'Awaiting Confirmation', class: 'badge--pending' },
  completed:             { label: 'Completed',             class: 'badge--completed' },
  cancelled:             { label: 'Cancelled',             class: 'badge--cancelled' },
};

export const PAYMENT_STATUSES = {
  unpaid:   { label: 'Unpaid',   class: 'badge--unpaid' },
  paid:     { label: 'Paid',     class: 'badge--paid' },
  refunded: { label: 'Refunded', class: 'badge--pending' },
};

export const KYC_DOC_TYPES = [
  { value: 'aadhar',          label: 'Aadhar Card' },
  { value: 'pan',             label: 'PAN Card' },
  { value: 'passport',        label: 'Passport' },
  { value: 'voter_id',        label: 'Voter ID' },
  { value: 'driving_license', label: 'Driving License' },
];

export const LOCATION_DOC_TYPES = [
  { value: 'utility_bill',   label: 'Utility Bill' },
  { value: 'bank_statement', label: 'Bank Statement' },
  { value: 'rent_agreement', label: 'Rent Agreement' },
  { value: 'aadhar',         label: 'Aadhar Card (with address)' },
  { value: 'passport',       label: 'Passport (with address)' },
];
