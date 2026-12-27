/** Prompts to start from: each names the people, the data, the steps and the rules, which is what the agents need. */
export type Idea = { id: string; icon: string; title: string; prompt: string };

export const IDEAS: Idea[] = [
  {
    id: "restaurant", icon: "🍽️", title: "Restaurant orders and kitchen",
    prompt: `A restaurant ordering system. Waiters open an order for a table and add dishes from the menu. Kitchen staff see the orders and move them from received to cooking to ready. Cashiers take the payment and close the order.

Rules:
- A table has only one open order at a time.
- A dish that is sold out cannot be ordered.
- An order can only be cancelled before the kitchen starts cooking.
- The total is the sum of the dishes, and an order can only be closed when it is fully paid.
- Only managers change the menu and the prices.`,
  },
  {
    id: "hotel", icon: "🏨", title: "Hotel reservations",
    prompt: `A hotel reservation system. Guests search room types and book a stay from one date to another. The front desk checks guests in and out, and housekeeping marks rooms as clean.

Rules:
- A room cannot be booked twice for overlapping dates.
- A guest can only be checked in to a room that is clean and free.
- Cancelling is free until 2 days before arrival; later, one night is charged.
- Checking out creates an invoice for the nights and the extras, and marks the room as needing cleaning.
- Guests see only their own reservations and invoices.`,
  },
  {
    id: "courses", icon: "🎓", title: "Online courses with certificates",
    prompt: `An online learning platform. Teachers publish courses with lessons and a final quiz. Students enrol, complete the lessons in order and take the quiz. Admins approve a course before it is published.

Rules:
- A course needs at least one lesson before it can be sent for approval.
- A student cannot enrol in the same course twice, or in a course that is full.
- The quiz opens only when every lesson is completed, and allows 3 attempts.
- A score of 70 or more creates a certificate with a unique number.
- Teachers only edit their own courses and see only their own students.`,
  },
  {
    id: "delivery", icon: "🚚", title: "Parcel delivery and tracking",
    prompt: `A parcel delivery service. Customers register a parcel with an address and a weight. Dispatchers assign parcels to drivers. Drivers pick them up and deliver them, and every step is added to the parcel's tracking history.

Rules:
- The price depends on the weight: 5 up to 2 kg, 9 up to 10 kg, 20 above that.
- A driver carries at most 10 parcels, and only drivers on duty get new ones.
- A parcel moves from registered to assigned to in transit to delivered, or to failed with a reason.
- After 3 failed attempts a parcel is returned to the sender.
- Customers see only their own parcels; drivers see the ones assigned to them.`,
  },
  {
    id: "leave", icon: "🏖️", title: "Leave requests for a company",
    prompt: `A leave management system for a company with several departments. Employees request leave from one date to another with a type (vacation, sick, unpaid). Their manager approves or rejects it. HR sets how many days each employee gets a year.

Rules:
- A vacation request cannot use more days than the employee has left.
- An employee cannot have two requests for overlapping dates.
- Approving takes the days off the balance; cancelling an approved request before it starts gives them back.
- Nobody approves their own request, and a rejection needs a reason.
- Employees see only their own requests; managers and HR see all of them.`,
  },
  {
    id: "events", icon: "🎟️", title: "Event tickets with check-in",
    prompt: `An event ticketing platform. Organisers create events with ticket types, each with a price and a number of seats. Visitors buy tickets, and staff at the door check them in with a ticket code.

Rules:
- A ticket type cannot sell more seats than it has, and sales stop when the event starts.
- One person buys at most 6 tickets for an event.
- Every ticket has a unique code and can be checked in only once.
- Tickets can be refunded until 1 day before the event, and the seat goes back on sale.
- Cancelling an event refunds all of its tickets.`,
  },
];
