const socket = io("http://localhost:5000");

socket.emit("join", { group_id: "study-group-1" });

socket.on("new_message", (data) => {
    displayMessage(data.sender, data.message);
});

document.getElementById("sendMessage").addEventListener("click", () => {
    const messageInput = document.getElementById("messageInput");
    const message = messageInput.value.trim();
    
    if (message) {
        fetch("http://localhost:5000/send_message", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ group_id: "study-group-1", sender: "User", message: message })
        });

        messageInput.value = "";
    }
});

function displayMessage(sender, message) {
    const chatMessages = document.getElementById("chatMessages");
    const msgDiv = document.createElement("div");
    msgDiv.classList.add("message", "sent");
    msgDiv.innerText = `${sender}: ${message}`;
    chatMessages.appendChild(msgDiv);
}
