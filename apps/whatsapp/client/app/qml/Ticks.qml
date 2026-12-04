import QtQuick 1.1

// Delivery state of an outgoing message: pending clock, sent, delivered, read (blue), failed.
Image {
    property string ack: "pending"
    smooth: true
    source: ack === "read" ? "../images/tick_read.png"
          : ack === "delivered" ? "../images/tick_delivered.png"
          : ack === "sent" ? "../images/tick_sent.png"
          : ack === "failed" ? "../images/tick_failed.png"
          : "../images/tick_pending.png"
}
