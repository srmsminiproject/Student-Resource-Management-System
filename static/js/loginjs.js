// script.js
document.getElementById('loginForm').addEventListener('submit', async function(event) {
    event.preventDefault();

    const formData = new FormData(this); // Collect form data

    const response = await fetch('http://localhost:5000/submit', {
        method: 'POST',
        body: formData
    });

    const data = await response.json();

    if (response.ok) {
        alert(data.message);
        window.location.href = 'index.html'; // Redirect to a dashboard or login page
    } else {
        alert('User already exists or error occurred');
    }
});
