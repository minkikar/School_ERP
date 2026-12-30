"""Fictional names and teaching material for the demo schools. No real person or school is represented."""

GIRLS = "Aanya Ananya Asha Bhavna Charvi Devika Diya Esha Gauri Ira Ishita Jhanvi Kavya Kiara Lakshmi Meera Myra Naina Nandini Nitya Pari Pooja Priya Radhika Rhea Riya Saanvi Sara Shreya Sneha Tanvi Tara Trisha Uma Vaidehi Vani Yamini Zara Fatima Harleen".split()
BOYS = "Aarav Abhinav Aditya Advait Akash Amar Arjun Arnav Aryan Atharv Ayaan Dev Dhruv Farhan Gautam Harsh Ishaan Jai Kabir Karan Krish Lakshya Manav Mihir Nakul Neel Nikhil Om Pranav Raghav Rehan Rohan Rudra Samar Shaurya Siddharth Tejas Uday Varun Vihaan Vivaan Yash Joel Gurpreet".split()
SURNAMES = "Acharya Bansal Bhat Chandra Chauhan Das Desai Deshmukh D'Souza Fernandes Ghosh Gupta Iyer Jain Jha Joshi Kapoor Khan Kulkarni Kumar Mehta Menon Mishra Mukherjee Nair Pandey Patel Patil Pillai Rao Rathore Reddy Roy Saxena Sen Shah Sharma Shetty Singh Sinha Thomas Varma Verma Yadav".split()
OCCUPATIONS = ["Engineer", "Teacher", "Doctor", "Shop owner", "Farmer", "Accountant", "Nurse", "Civil servant", "Designer", "Homemaker", "Driver", "Lawyer"]
STREETS = ["Lake View Road", "Tea Garden Lane", "Church Hill", "Market Street", "Mill Road", "Station Road", "Eucalyptus Avenue", "Temple Street"]
STOPS = ["Bedford Circle", "Lawley Road", "Wellington Gate", "Sims Park", "Aravenkadu", "Kotagiri Junction", "Ketti Valley", "Lovedale", "Fingerpost", "Charring Cross", "Hill Bunk", "Grand Corner", "Mission Hill", "Library Square", "Upper Coonoor"]

BOOKS = [
    ("The Room on the Roof", "Ruskin Bond", "Fiction"), ("Swami and Friends", "R. K. Narayan", "Fiction"), ("Malgudi Days", "R. K. Narayan", "Fiction"), ("The Blue Umbrella", "Ruskin Bond", "Fiction"), ("Panther's Moon", "Ruskin Bond", "Fiction"),
    ("Wings of Fire", "A. P. J. Abdul Kalam", "Biography"), ("The Story of My Experiments with Truth", "M. K. Gandhi", "Biography"), ("The Discovery of India", "Jawaharlal Nehru", "History"), ("India: A History in Objects", "T. Richard Blurton", "History"),
    ("A Brief History of Time", "Stephen Hawking", "Science"), ("The Selfish Gene", "Richard Dawkins", "Science"), ("Surely You're Joking, Mr Feynman!", "Richard Feynman", "Science"), ("The Man Who Knew Infinity", "Robert Kanigel", "Mathematics"),
    ("Fermat's Last Theorem", "Simon Singh", "Mathematics"), ("Charlotte's Web", "E. B. White", "Children"), ("The Jungle Book", "Rudyard Kipling", "Children"), ("Matilda", "Roald Dahl", "Children"), ("The Adventures of Feluda", "Satyajit Ray", "Children"),
    ("Godaan", "Premchand", "Hindi"), ("Gitanjali", "Rabindranath Tagore", "Poetry"), ("Madhushala", "Harivansh Rai Bachchan", "Hindi"), ("Around the World in Eighty Days", "Jules Verne", "Fiction"), ("Treasure Island", "R. L. Stevenson", "Fiction"),
    ("The Hobbit", "J. R. R. Tolkien", "Fiction"), ("Oxford School Atlas", "Oxford University Press", "Reference"), ("Concise English Dictionary", "Oxford University Press", "Reference"), ("Silent Spring", "Rachel Carson", "Science"), ("The Diary of a Young Girl", "Anne Frank", "Biography"),
]
ITEMS = [("CHK", "Chalk, white", "box", 40, 15), ("DUS", "Duster", "piece", 60, 20), ("A4P", "A4 paper", "ream", 85, 30), ("PEN", "Whiteboard marker", "box", 12, 15), ("REG", "Attendance register", "piece", 25, 10), ("BEA", "Beaker, 250 ml", "piece", 64, 20), ("TTB", "Test tubes", "pack", 18, 10),
         ("FIR", "First-aid refill", "set", 6, 8), ("SAN", "Hand soap", "litre", 22, 10), ("BUL", "LED bulb", "piece", 30, 12), ("FOO", "Football", "piece", 9, 6), ("SHU", "Shuttlecocks", "box", 4, 5)]
ASSETS = [("Projector", "Classroom"), ("Microscope", "Laboratory"), ("Desktop computer", "Computers"), ("Water purifier", "Facilities"), ("Generator", "Facilities"), ("Public address system", "Facilities"), ("Printer", "Computers"), ("Harmonium", "Music")]

SCIENCE = [
    ("Light", [
        ("How we see things", "We see an object when light from it reaches our eyes. Some objects, like the Sun or a lamp, make their own light. Most only reflect it.\n\nTry this: look at your desk in a dark room, then switch on a lamp. The desk hasn't changed. What reaches your eyes has.\n\nKey idea: light travels in straight lines, which is why shadows have sharp edges."),
        ("Laws of reflection", "When a ray meets a plane mirror:\n\n1. The angle of incidence equals the angle of reflection.\n2. The incident ray, the reflected ray and the normal lie in the same plane.\n\nMeasure angles from the normal, not from the mirror. This is the most common mistake in diagrams."),
        ("Refraction through glass", "Light changes speed when it passes from one material to another, so it bends. Going from air into glass it slows down and bends towards the normal. Coming out, it bends away.\n\nThe refractive index tells us how much slower light travels in a material than in vacuum."),
    ]),
    ("Electricity", [
        ("Current and potential difference", "Current is the rate at which charge flows. It is measured in amperes. Potential difference is what pushes charge through a circuit, measured in volts.\n\nAn ammeter goes in series. A voltmeter goes in parallel."),
        ("Ohm's law", "For a metal conductor at constant temperature, V = I × R.\n\nWorked example: a 6 V battery drives 0.5 A through a wire. R = V / I = 6 / 0.5 = 12 ohms."),
    ]),
]
FOUR = "abcd"
QUESTIONS = [
    ("single", "A ray strikes a plane mirror at 35° to the normal. What is the angle of reflection?", ["35°", "55°", "70°", "145°"], "a", 1, "easy", "Reflection", "The angles of incidence and reflection are equal."),
    ("single", "Which instrument is connected in parallel?", ["Ammeter", "Voltmeter", "Rheostat", "Switch"], "b", 1, "easy", "Electricity", "A voltmeter measures the difference between two points, so it sits across them."),
    ("single", "Light passing from air into glass bends…", ["away from the normal", "towards the normal", "not at all", "back along its path"], "b", 1, "medium", "Refraction", "It slows down in glass, so it bends towards the normal."),
    ("multiple", "Which of these make their own light?", ["The Sun", "The Moon", "A candle", "A mirror"], "ac", 2, "medium", "Light", "The Moon and a mirror only reflect light."),
    ("true_false", "A plane mirror forms a virtual image.", None, True, 1, "easy", "Reflection", "The rays only appear to meet behind the mirror."),
    ("true_false", "Resistance is measured in volts.", None, False, 1, "easy", "Electricity", "It is measured in ohms."),
    ("fill_blank", "The unit of electric current is the ____.", None, [["ampere", "amp", "A"]], 1, "easy", "Electricity", ""),
    ("matching", "Match each quantity to its unit.", None, [("Current", "Ampere"), ("Resistance", "Ohm"), ("Potential difference", "Volt")], 3, "medium", "Electricity", ""),
    ("short", "Name the bending of light at the boundary of two materials.", None, ["refraction"], 1, "easy", "Refraction", ""),
    ("long", "A 12 V battery is connected to a 4 ohm resistor. Find the current, and explain what happens to it if the resistance is doubled.", None, "I = V/R = 3 A. Doubling R halves the current to 1.5 A.", 3, "hard", "Electricity", ""),
]
CIRCULARS = [
    ("Winter timings from Monday", "From Monday the school day starts at 8:30 am and ends at 2:30 pm. Buses will run thirty minutes later than usual. Please make sure your child carries a sweater and a water bottle.", ["parents", "students", "staff"]),
    ("Annual day rehearsals", "Rehearsals for the annual day are held in the hall from 2 pm to 3 pm on weekdays. Students taking part should bring a light snack. Class teachers have the list of names.", ["parents", "students"]),
    ("Library week", "Every class will spend one extra period in the library this week. Students may borrow one additional book until the end of the month.", ["parents", "students"]),
    ("Staff meeting on Friday", "All teaching staff are requested to meet in the staff room at 3 pm on Friday to plan the pre-board examinations.", ["staff"]),
]
