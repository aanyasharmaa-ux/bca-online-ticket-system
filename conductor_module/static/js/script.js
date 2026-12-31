
// Show / Hide Password

const passwordInput = document.getElementById("password");
const showPassword = document.getElementById("showPassword");

if (showPassword && passwordInput) {
    showPassword.addEventListener("change", function () {
        if (this.checked) {
            passwordInput.type = "text";
        } else {
            passwordInput.type = "password";
        }
    });
}
